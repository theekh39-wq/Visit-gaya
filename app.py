import asyncio
import os
import random
import re
import socket
import ssl
import threading
import time
import uuid
import aiohttp
from flask import Flask, jsonify, request
from token_manager import ensure_all_tokens, load_accounts, load_proxies, load_saved_tokens
from utils import (
    CLUSTER_SERVERS,
    GEN_UA_UNITY,
    GEN_UVER,
    RELEASE_VERSION,
    create_encrypted_uid_payload,
    extract_profile_info,
    get_server_url,
)

app = Flask(__name__)

DEFAULT_VISITS = 10000
DEFAULT_TOKEN_DELAY = 1.05
DEFAULT_MAX_CONCURRENCY = 200
DEFAULT_MAX_ACCOUNTS = 0
MIN_VALID_BODY_BYTES = 32
REQUEST_TIMEOUT = 12
MAX_STORED_JOBS = 50

_JOBS = {}
_JOBS_LOCK = threading.Lock()


def build_headers(token, host, ts_val=None):
    return {
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {token}",
        "Connection": "Keep-Alive",
        "Content-Type": "application/x-www-form-urlencoded",
        "Host": host,
        "ReleaseVersion": RELEASE_VERSION,
        "User-Agent": GEN_UA_UNITY,
        "X-GA": "v1 1",
        "X-GA-SV": str(int(ts_val if ts_val is not None else time.time())),
        "X-Unity-Version": GEN_UVER,
    }


def extract_host(server_url):
    return re.sub(r"^https?://", "", str(server_url)).split("/")[0]


def _prune_old_jobs_locked():
    if len(_JOBS) <= MAX_STORED_JOBS:
        return
    ordered = sorted(_JOBS.items(), key=lambda kv: kv[1].get("started_at", 0))
    for job_id, _ in ordered[: len(_JOBS) - MAX_STORED_JOBS]:
        _JOBS.pop(job_id, None)


def _update_job(job_id, **fields):
    if not job_id:
        return
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is not None:
            job.update(fields)


async def probe_target_server(session, uid, payload, tokens):
    tokens_by_server = {}
    server_order = []

    for entry in tokens:
        srv = get_server_url(entry.get("region", ""), entry.get("server_url"))
        if srv not in tokens_by_server:
            tokens_by_server[srv] = []
            server_order.append(srv)
        if len(tokens_by_server[srv]) < 3:
            tokens_by_server[srv].append(entry["token"])

    for srv in CLUSTER_SERVERS:
        if srv not in tokens_by_server and tokens:
            tokens_by_server[srv] = [t["token"] for t in tokens[:2]]
            server_order.append(srv)

    for srv in server_order:
        url = f"{srv}/GetPlayerPersonalShow"
        host = extract_host(srv)
        for tok in tokens_by_server[srv]:
            headers = build_headers(tok, host)
            try:
                async with session.post(url, data=payload, headers=headers) as resp:
                    if resp.status != 200:
                        continue
                    body = await resp.read()
                    if not body or len(body) < MIN_VALID_BODY_BYTES:
                        continue
                    profile = extract_profile_info(body)
                    if profile and (profile["uid"] == uid or profile["nickname"]):
                        return srv, profile, tok
            except Exception:
                continue

    fallback_srv = server_order[0] if server_order else "https://clientbp.ppmainecoonghj.com"
    return fallback_srv, None, None


async def dispatch_paced_visits(
    uid,
    tokens,
    target_visits,
    token_delay,
    max_concurrency,
    proxies=None,
    job_id=None,
):
    payload = create_encrypted_uid_payload(uid)
    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    conn_limit = max(32, min(max_concurrency, max(len(tokens), 1)))
    connector = aiohttp.TCPConnector(
        family=socket.AF_INET,
        limit=conn_limit,
        limit_per_host=conn_limit,
        ssl=ssl_ctx,
        keepalive_timeout=45,
        ttl_dns_cache=300,
        enable_cleanup_closed=True,
    )
    timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT, connect=5)

    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        target_server, profile, probe_token = await probe_target_server(session, uid, payload, tokens)

        # ── FALLBACK: if probe found nothing, try known-good servers directly ──
        if not profile:
            fallback_candidates = ["https://clientbp.ppmainecoonghj.com"]
            for srv in CLUSTER_SERVERS:
                if srv not in fallback_candidates:
                    fallback_candidates.append(srv)

            for fallback_srv in fallback_candidates:
                host = extract_host(fallback_srv)
                for t in tokens[:5]:
                    tok = str(t.get("token") or "").strip()
                    if not tok:
                        continue
                    headers = build_headers(tok, host)
                    try:
                        async with session.post(
                            f"{fallback_srv}/GetPlayerPersonalShow",
                            data=payload, headers=headers,
                        ) as resp:
                            if resp.status != 200:
                                continue
                            body = await resp.read()
                            if len(body) < MIN_VALID_BODY_BYTES:
                                continue
                            cand_profile = extract_profile_info(body)
                            if cand_profile and (
                                cand_profile.get("uid") == uid or cand_profile.get("nickname")
                            ):
                                profile = cand_profile
                                target_server = fallback_srv
                                probe_token = tok
                                break
                    except Exception:
                        continue
                if profile:
                    break

        if not profile:
            return {
                "ok": False,
                "profile": None,
                "server_url": target_server,
                "verified": 0,
                "failed": 0,
                "throttled": 0,
                "dead_tokens": 0,
                "accounts_used": 0,
                "detail": f"Probe failed on {target_server}",
            }

        detected_region = str(profile.get("region") or "").upper()
        if detected_region in ("IND", "IN"):
            matched_tokens = [
                t for t in tokens
                if str(t.get("region") or "").upper() in ("IND", "IN")
                or get_server_url(t.get("region", ""), t.get("server_url")) == target_server
            ]
        else:
            matched_tokens = [
                t for t in tokens
                if str(t.get("region") or "").upper() not in ("IND", "IN")
                or get_server_url(t.get("region", ""), t.get("server_url")) == target_server
            ]

        unique_tokens = []
        seen_tok = set()
        for t in (matched_tokens if matched_tokens else tokens):
            tok_str = str(t.get("token") or "").strip()
            if tok_str and tok_str not in seen_tok:
                seen_tok.add(tok_str)
                unique_tokens.append(tok_str)

        pool_size = len(unique_tokens)
        if pool_size == 0:
            return {
                "ok": False,
                "profile": profile,
                "server_url": target_server,
                "verified": 0,
                "failed": 0,
                "throttled": 0,
                "dead_tokens": 0,
                "accounts_used": 0,
                "detail": "No matching region tokens available",
            }

        random.shuffle(unique_tokens)
        endpoint_url = f"{target_server}/GetPlayerPersonalShow"
        host = extract_host(target_server)
        sem = asyncio.Semaphore(min(max_concurrency, pool_size))
        stop_evt = asyncio.Event()
        start_t = time.perf_counter()

        state = {
            "verified": 1,
            "failed": 0,
            "throttled": 0,
            "dead_tokens": 0,
            "attempts": 1,
            "in_flight": 0,
            "consecutive_fail": 0,
        }
        max_attempts = max(target_visits + 50, int(target_visits * 1.35))
        proxy_list = list(proxies) if proxies else []

        _update_job(
            job_id,
            status="running",
            region=detected_region or "AUTO",
            nickname=profile.get("nickname", ""),
            level=profile.get("level", 0),
            likes=profile.get("likes", 0),
            accounts_used=pool_size,
            visits_sent=1,
            failed=0,
            throttled=0,
            dead_tokens=0,
        )

        if target_visits <= 1:
            return {
                "ok": True,
                "profile": profile,
                "server_url": target_server,
                "verified": 1,
                "failed": 0,
                "throttled": 0,
                "dead_tokens": 0,
                "accounts_used": pool_size,
                "detail": "",
            }

        async def token_worker(worker_idx, token_str):
            if token_delay > 0 and pool_size > 1:
                stagger = (worker_idx / pool_size) * min(token_delay, 1.5)
                if stagger > 0:
                    await asyncio.sleep(stagger)

            last_sent_sec = int(time.time()) if token_str == probe_token else 0
            fail_streak = 0
            proxy_url = proxy_list[worker_idx % len(proxy_list)] if proxy_list else None

            while not stop_evt.is_set():
                if state["verified"] >= target_visits:
                    stop_evt.set()
                    return
                if state["attempts"] >= max_attempts:
                    stop_evt.set()
                    return
                if state["verified"] + state["in_flight"] >= target_visits:
                    await asyncio.sleep(0.05)
                    continue

                if token_delay >= 1.0:
                    now_sec = int(time.time())
                    if now_sec <= last_sent_sec:
                        await asyncio.sleep(max(0.05, (last_sent_sec + 1.02) - time.time()))
                        if stop_evt.is_set() or state["verified"] >= target_visits:
                            return

                state["attempts"] += 1
                state["in_flight"] += 1
                t_req = time.perf_counter()
                now_ts = int(time.time())
                headers = build_headers(token_str, host, ts_val=now_ts)
                last_sent_sec = now_ts

                status_code = 0
                body_len = 0
                try:
                    async with sem:
                        async with session.post(endpoint_url, data=payload, headers=headers, proxy=proxy_url) as resp:
                            body = await resp.read()
                            status_code = resp.status
                            body_len = len(body) if body else 0
                except Exception:
                    status_code = 0
                    body_len = 0
                finally:
                    state["in_flight"] = max(0, state["in_flight"] - 1)

                if status_code == 200 and body_len >= MIN_VALID_BODY_BYTES:
                    fail_streak = 0
                    state["consecutive_fail"] = 0
                    if state["verified"] < target_visits:
                        state["verified"] += 1
                        if state["verified"] >= target_visits:
                            stop_evt.set()
                elif status_code in (401, 403):
                    state["failed"] += 1
                    state["dead_tokens"] += 1
                    return
                elif status_code in (429, 503) or (status_code == 200 and body_len < MIN_VALID_BODY_BYTES):
                    fail_streak += 1
                    state["throttled"] += 1
                    state["failed"] += 1
                    state["consecutive_fail"] += 1
                    if fail_streak >= 6:
                        state["dead_tokens"] += 1
                        return
                    await asyncio.sleep(max(token_delay * 1.8, 1.5))
                    continue
                else:
                    fail_streak += 1
                    state["failed"] += 1
                    state["consecutive_fail"] += 1
                    if fail_streak >= 6:
                        state["dead_tokens"] += 1
                        return

                if state["consecutive_fail"] >= max(200, pool_size * 4):
                    stop_evt.set()
                    return

                if job_id and (state["attempts"] % 25 == 0 or state["verified"] >= target_visits):
                    _update_job(
                        job_id,
                        visits_sent=min(state["verified"], target_visits),
                        failed=state["failed"],
                        throttled=state["throttled"],
                        dead_tokens=state["dead_tokens"],
                        active_tokens=max(0, pool_size - state["dead_tokens"]),
                        time_taken_sec=round(time.perf_counter() - start_t, 2),
                    )

                if stop_evt.is_set() or state["verified"] >= target_visits:
                    return

                if token_delay > 0:
                    elapsed_req = time.perf_counter() - t_req
                    jitter = random.uniform(0.0, min(0.18, token_delay * 0.15))
                    wait_sec = (token_delay + jitter) - elapsed_req
                    if wait_sec > 0:
                        await asyncio.sleep(wait_sec)

        await asyncio.gather(*(token_worker(i, tok) for i, tok in enumerate(unique_tokens)))

        return {
            "ok": True,
            "profile": profile,
            "server_url": target_server,
            "verified": min(state["verified"], target_visits),
            "failed": state["failed"],
            "throttled": state["throttled"],
            "dead_tokens": state["dead_tokens"],
            "accounts_used": pool_size,
            "detail": "",
        }


async def run_send_visit(
    uid,
    target_visits,
    token_delay,
    max_concurrency,
    max_accounts,
    use_proxy=False,
    job_id=None,
):
    bd_tokens, ind_tokens = load_saved_tokens()
    if max_accounts and max_accounts > 0:
        tokens = bd_tokens[:max_accounts] + ind_tokens[:max_accounts]
    else:
        tokens = bd_tokens + ind_tokens

    total_accounts = len(load_accounts()) or (len(bd_tokens) + len(ind_tokens))
    login_failed = 0
    last_error = ""

    if not tokens:
        tokens, total_accounts, login_failed, last_error = await ensure_all_tokens(
            force=False,
            concurrency=12,
            max_accounts=max_accounts if max_accounts and max_accounts > 0 else None,
        )

    if not tokens:
        return {
            "ok": False,
            "error": "No valid JWT tokens in token_bd.json / ind.json",
            "detail": last_error,
            "total_accounts": total_accounts,
            "login_failed": login_failed,
        }

    proxies = load_proxies() if use_proxy else None
    res = await dispatch_paced_visits(
        uid=uid,
        tokens=tokens,
        target_visits=target_visits,
        token_delay=token_delay,
        max_concurrency=max_concurrency,
        proxies=proxies,
        job_id=job_id,
    )
    res["total_accounts"] = total_accounts
    res["login_failed"] = login_failed
    return res


def _background_runner(job_id, uid, target_visits, token_delay, max_concurrency, max_accounts, use_proxy):
    start_t = time.perf_counter()
    try:
        result = asyncio.run(
            run_send_visit(
                uid=uid,
                target_visits=target_visits,
                token_delay=token_delay,
                max_concurrency=max_concurrency,
                max_accounts=max_accounts,
                use_proxy=use_proxy,
                job_id=job_id,
            )
        )
        elapsed = round(time.perf_counter() - start_t, 2)
        if result["ok"]:
            profile = result["profile"]
            used = result["accounts_used"]
            _update_job(
                job_id,
                status="completed",
                done=True,
                region=profile.get("region", "AUTO"),
                nickname=profile.get("nickname", ""),
                level=profile.get("level", 0),
                likes=profile.get("likes", 0),
                visits_sent=result["verified"],
                failed=result["failed"],
                throttled=result["throttled"],
                dead_tokens=result["dead_tokens"],
                accounts_used=used,
                visits_per_account=round(result["verified"] / used, 1) if used else 0,
                time_taken_sec=elapsed,
            )
        else:
            _update_job(
                job_id,
                status="failed",
                done=True,
                message=result.get("error") or result.get("detail") or "Visit dispatch failed",
                time_taken_sec=elapsed,
            )
    except Exception as e:
        _update_job(
            job_id,
            status="failed",
            done=True,
            message=f"{type(e).__name__}: {str(e)[:120]}",
            time_taken_sec=round(time.perf_counter() - start_t, 2),
        )


@app.route("/info", methods=["GET"])
def index():
    accounts = load_accounts()
    bd_tokens, ind_tokens = load_saved_tokens()
    return jsonify({
        "service": "FF Auto-Region Profile Visit API",
        "version": RELEASE_VERSION,
        "accounts_in_file": len(accounts),
        "token_bd_valid": len(bd_tokens),
        "ind_json_valid": len(ind_tokens),
        "default_visits": DEFAULT_VISITS,
        "default_token_delay_sec": DEFAULT_TOKEN_DELAY,
        "endpoints": [
            "/send-visit?uid=10609031393",
            "/send-visit?uid=10609031393&count=10000&delay=1.05",
            "/send-visit?uid=10609031393&bg=1",
            "/status?job_id=<id>",
            "/refresh",
        ],
    })


@app.route("/refresh", methods=["GET"])
def refresh_tokens():
    force = request.args.get("force", "0") in ("1", "true", "yes")
    limit_param = request.args.get("limit")
    max_acc = int(limit_param) if limit_param and limit_param.isdigit() and int(limit_param) > 0 else None
    start_time = time.perf_counter()
    tokens, total_accounts, login_failed, last_error = asyncio.run(
        ensure_all_tokens(force=force, concurrency=12, max_accounts=max_acc)
    )
    bd_tokens, ind_tokens = load_saved_tokens()
    elapsed = round(time.perf_counter() - start_time, 2)
    resp = {
        "status": "success" if tokens else "failed",
        "accounts_in_file": total_accounts,
        "token_bd_valid": len(bd_tokens),
        "ind_json_valid": len(ind_tokens),
        "valid_tokens": len(tokens),
        "login_failed": login_failed,
        "time_taken_sec": elapsed,
    }
    if last_error and not tokens:
        resp["detail"] = last_error
    return jsonify(resp)


@app.route("/status", methods=["GET"])
def job_status():
    job_id = request.args.get("job_id", "").strip()
    with _JOBS_LOCK:
        if not job_id:
            return jsonify({"jobs": list(_JOBS.values())[-10:]})
        job = _JOBS.get(job_id)
        if not job:
            return jsonify({"status": "error", "message": "Job not found"}), 404
        return jsonify(dict(job)), 200


@app.route("/send-visit", methods=["GET"])
def send_visit():
    uid_str = request.args.get("uid", "").strip()
    if not uid_str.isdigit():
        return jsonify({"status": "error", "message": "Valid uid parameter required"}), 400

    try:
        target_visits = int(request.args.get("count", DEFAULT_VISITS))
    except ValueError:
        target_visits = DEFAULT_VISITS
    target_visits = max(1, min(target_visits, 50000))

    try:
        token_delay = float(request.args.get("delay", DEFAULT_TOKEN_DELAY))
    except ValueError:
        token_delay = DEFAULT_TOKEN_DELAY
    token_delay = max(0.0, min(token_delay, 5.0))

    try:
        max_concurrency = int(request.args.get("concurrency", DEFAULT_MAX_CONCURRENCY))
    except ValueError:
        max_concurrency = DEFAULT_MAX_CONCURRENCY
    max_concurrency = max(1, min(max_concurrency, 500))

    acc_param = request.args.get("accounts")
    max_accounts = int(acc_param) if acc_param and acc_param.isdigit() and int(acc_param) > 0 else DEFAULT_MAX_ACCOUNTS
    use_proxy = request.args.get("proxy", "0") in ("1", "true", "yes")
    run_bg = request.args.get("bg", "0") in ("1", "true", "yes")

    if run_bg:
        job_id = uuid.uuid4().hex[:12]
        with _JOBS_LOCK:
            _JOBS[job_id] = {
                "job_id": job_id,
                "status": "starting",
                "done": False,
                "uid": int(uid_str),
                "target_visits": target_visits,
                "delay_per_token_sec": token_delay,
                "visits_sent": 0,
                "failed": 0,
                "throttled": 0,
                "dead_tokens": 0,
                "accounts_used": 0,
                "started_at": time.time(),
                "time_taken_sec": 0.0,
            }
            _prune_old_jobs_locked()
        th = threading.Thread(
            target=_background_runner,
            args=(job_id, int(uid_str), target_visits, token_delay, max_concurrency, max_accounts, use_proxy),
            daemon=True,
        )
        th.start()
        return jsonify({
            "status": "queued",
            "job_id": job_id,
            "uid": int(uid_str),
            "target_visits": target_visits,
            "delay_per_token_sec": token_delay,
            "status_url": f"/status?job_id={job_id}",
        }), 202

    start_time = time.perf_counter()
    result = asyncio.run(
        run_send_visit(
            uid=int(uid_str),
            target_visits=target_visits,
            token_delay=token_delay,
            max_concurrency=max_concurrency,
            max_accounts=max_accounts,
            use_proxy=use_proxy,
        )
    )
    elapsed = round(time.perf_counter() - start_time, 2)

    if not result["ok"]:
        message = result.get("error") or result.get("detail") or "Player not found or region mismatch"
        body = {
            "status": "failed",
            "uid": int(uid_str),
            "message": message,
            "accounts_in_file": result["total_accounts"],
            "login_failed": result["login_failed"],
            "time_taken_sec": elapsed,
        }
        if result.get("detail") and result.get("detail") != message:
            body["detail"] = result["detail"]
        return jsonify(body), 502

    profile = result["profile"]
    accounts_used = result["accounts_used"]
    verified = result["verified"]
    return jsonify({
        "status": "success",
        "uid": int(uid_str),
        "region": profile.get("region", "AUTO"),
        "nickname": profile.get("nickname", ""),
        "level": profile.get("level", 0),
        "likes": profile.get("likes", 0),
        "target_visits": target_visits,
        "visits_sent": verified,
        "failed": result["failed"],
        "time_taken_sec": elapsed,
    }), 200


# ───────────── AUTO LOOP ─────────────
AUTO_UID = int(os.environ.get("AUTO_UID", "2287422745"))
AUTO_VISITS = int(os.environ.get("AUTO_VISITS", str(DEFAULT_VISITS)))
AUTO_PAUSE = float(os.environ.get("AUTO_PAUSE", "5"))
AUTO_REFRESH_HOURS = float(os.environ.get("AUTO_REFRESH_HOURS", "6"))

AUTO = {"on": False, "uid": AUTO_UID, "round": 0, "total_sent": 0, "total_failed": 0, "job_id": None, "last": None,
        "last_error": "", "started_at": None, "stop": threading.Event(), "thread": None}
_AUTO_LOCK = threading.Lock()


def _tokens_age_hours():
    try:
        from token_manager import _search_dirs
        newest = max(os.path.getmtime(os.path.join(d, f)) for d in _search_dirs()
                     for f in ("token_bd.json", "ind.json") if os.path.exists(os.path.join(d, f)))
        return (time.time() - newest) / 3600
    except Exception:
        return 999.0


def _auto_refresh_tokens(why):
    print(f"[AUTO] refreshing tokens ({why}) ...", flush=True)
    try:
        tokens, total, failed, err = asyncio.run(ensure_all_tokens(force=True, concurrency=12))
        print(f"[AUTO] tokens ready: {len(tokens)} valid / {total} accounts (login failed: {failed})", flush=True)
        return len(tokens)
    except Exception as e:
        AUTO["last_error"] = f"refresh: {type(e).__name__}: {str(e)[:120]}"
        print(f"[AUTO] token refresh error: {e}", flush=True)
        return 0


def _auto_loop():
    fails = 0
    last_refresh = time.time() - (min(_tokens_age_hours(), AUTO_REFRESH_HOURS * 2) * 3600)
    while not AUTO["stop"].is_set():
        if time.time() - last_refresh > AUTO_REFRESH_HOURS * 3600 or fails >= 2:
            _auto_refresh_tokens("scheduled" if fails < 2 else "rounds are failing")
            last_refresh = time.time()
        AUTO["round"] += 1
        t0 = time.perf_counter()
        ok_round = False
        jid = uuid.uuid4().hex[:12]
        with _JOBS_LOCK:
            _JOBS[jid] = {"job_id": jid, "status": "starting", "done": False, "uid": AUTO["uid"], "visits_sent": 0,
                          "failed": 0, "dead_tokens": 0, "accounts_used": 0, "started_at": time.time()}
            _prune_old_jobs_locked()
        AUTO["job_id"] = jid
        try:
            res = asyncio.run(run_send_visit(uid=AUTO["uid"], target_visits=AUTO_VISITS, token_delay=DEFAULT_TOKEN_DELAY,
                                             max_concurrency=DEFAULT_MAX_CONCURRENCY, max_accounts=0, job_id=jid))
            took = round(time.perf_counter() - t0, 1)
            if res.get("ok"):
                sent = res["verified"]
                AUTO["total_sent"] += sent
                AUTO["total_failed"] += res["failed"]
                AUTO["last"] = {"round": AUTO["round"], "sent": sent, "failed": res["failed"], "dead_tokens": res["dead_tokens"],
                                "accounts_used": res["accounts_used"], "seconds": took}
                ok_round = sent > 0
                AUTO["last_error"] = "" if ok_round else "round sent 0 visits"
                print(f"[AUTO] round {AUTO['round']}: {sent}/{AUTO_VISITS} visits, dead tokens {res['dead_tokens']}, "
                      f"{took}s | total {AUTO['total_sent']}", flush=True)
                if res["dead_tokens"] and res["dead_tokens"] >= max(1, res["accounts_used"] // 2):
                    last_refresh = 0
            else:
                AUTO["last_error"] = str(res.get("error") or res.get("detail") or "round failed")[:160]
                print(f"[AUTO] round {AUTO['round']} failed: {AUTO['last_error']}", flush=True)
        except Exception as e:
            AUTO["last_error"] = f"{type(e).__name__}: {str(e)[:140]}"
            print(f"[AUTO] round {AUTO['round']} error: {AUTO['last_error']}", flush=True)
        _update_job(jid, done=True, status="completed" if ok_round else "failed")
        AUTO["job_id"] = None
        fails = 0 if ok_round else fails + 1
        AUTO["stop"].wait(AUTO_PAUSE if ok_round else min(300, 15 * fails))
    AUTO["on"] = False
    print("[AUTO] stopped", flush=True)


def start_auto():
    with _AUTO_LOCK:
        if AUTO["thread"] and AUTO["thread"].is_alive():
            return False
        AUTO["stop"].clear()
        AUTO.update(on=True, started_at=time.time(), thread=threading.Thread(target=_auto_loop, daemon=True))
        AUTO["thread"].start()
        print(f"[AUTO] started -> uid {AUTO['uid']}, {AUTO_VISITS} visits per round, {AUTO_PAUSE}s pause", flush=True)
        return True


def _auto_view():
    v = {k: v for k, v in AUTO.items() if k not in ("stop", "thread", "job_id")}
    with _JOBS_LOCK:
        job = dict(_JOBS.get(AUTO["job_id"]) or {})
    rs, rf = job.get("visits_sent", 0), job.get("failed", 0)
    v.update(round_success=rs, round_fail=rf, round_target=AUTO_VISITS,
             total_success=AUTO["total_sent"] + rs, total_fail=AUTO["total_failed"] + rf,
             active_tokens=job.get("active_tokens", job.get("accounts_used", 0)),
             running=bool(AUTO["job_id"]))
    return v


@app.route("/auto", methods=["GET"])
def auto_status():
    return jsonify(_auto_view())


@app.route("/auto/stop", methods=["GET"])
def auto_stop():
    AUTO["stop"].set()
    return jsonify({"status": "stopping", **_auto_view()})


@app.route("/auto/start", methods=["GET"])
def auto_start():
    started = start_auto()
    return jsonify({"status": "started" if started else "already running", **_auto_view()})


DASH_HTML = """<!doctype html><html lang="bn"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>TYNEX Status</title>
<style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#0a0f1c;color:#e8eefc;font:15px system-ui,sans-serif;padding:16px;max-width:560px;margin:auto}
h1{font-size:20px;margin:8px 0 2px;text-align:center}.sub{color:#8da2c4;text-align:center;font-size:13px;margin-bottom:14px}
.chip{display:inline-block;padding:4px 12px;border-radius:99px;font-size:13px;font-weight:700}.on{background:#14532d;color:#86efac}.off{background:#7f1d1d;color:#fca5a5}.wait{background:#713f12;color:#fde68a}
.top{text-align:center;margin-bottom:12px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.card{background:#111a2e;border:1px solid #1f2d4a;border-radius:14px;padding:14px;text-align:center}
.card b{display:block;font-size:34px;margin:6px 0 2px}.ok b{color:#4ade80}.bad b{color:#f87171}
.lbl{color:#9fb2d4;font-size:13px}.small{color:#7f93b5;font-size:12px}
.bar{height:12px;background:#1f2d4a;border-radius:8px;overflow:hidden;margin:14px 0 4px}.bar i{display:block;height:100%;width:0;background:linear-gradient(90deg,#22c55e,#38bdf8);transition:width .6s}
.row{display:flex;justify-content:space-between;margin:6px 2px;color:#b6c5e2;font-size:14px}
.err{margin-top:10px;color:#fca5a5;font-size:13px;word-break:break-word;text-align:center}
.btns{display:flex;gap:10px;margin-top:16px}button{flex:1;padding:12px;border:0;border-radius:12px;font-weight:700;font-size:15px;cursor:pointer}
#st{background:#ef4444;color:#fff}#go{background:#22c55e;color:#04210f}
.tabs{display:flex;gap:8px;margin-bottom:14px}.tab{flex:1;padding:10px;border-radius:10px;background:#111a2e;border:1px solid #1f2d4a;color:#9fb2d4;font-weight:700;cursor:pointer;text-align:center}
.tab.active{background:#1f2d4a;color:#e8eefc}
.form{background:#111a2e;border:1px solid #1f2d4a;border-radius:14px;padding:14px;margin-bottom:12px}
.form label{display:block;color:#9fb2d4;font-size:13px;margin:8px 0 4px}
.form input{width:100%;padding:11px;border-radius:10px;border:1px solid #1f2d4a;background:#0a0f1c;color:#e8eefc;font-size:15px}
.chk{display:flex;align-items:center;gap:8px;margin-top:10px;color:#b6c5e2;font-size:14px}
.chk input{width:auto;padding:0}
#msg{margin-top:10px;font-size:13px;text-align:center;word-break:break-word}
.panel{display:none}.panel.show{display:block}
</style></head><body>
<h1>TYNEX OFFICIAL</h1><div class="sub">Live Status &amp; Visits</div>

<div class="tabs">
  <div class="tab active" id="tab-auto" onclick="showTab('auto')">Auto Loop</div>
  <div class="tab" id="tab-visit" onclick="showTab('visit')">Send Visits</div>
</div>

<!-- AUTO PANEL -->
<div class="panel show" id="panel-auto">
  <div class="top"><span id="chip" class="chip wait">...</span></div>
  <div class="grid">
   <div class="card ok"><div class="lbl">✅ Success &middot; সফল</div><b id="ts">0</b><div class="small">এই রাউন্ডে: <span id="rs">0</span></div></div>
   <div class="card bad"><div class="lbl">❌ Fail &middot; ব্যর্থ</div><b id="tf">0</b><div class="small">এই রাউন্ডে: <span id="rf">0</span></div></div>
  </div>
  <div class="bar"><i id="pb"></i></div>
  <div class="row"><span>Round &middot; রাউন্ড</span><b id="rd">0</b></div>
  <div class="row"><span>Progress</span><b id="pc">0%</b></div>
  <div class="row"><span>Active accounts</span><b id="ac">0</b></div>
  <div class="err" id="er"></div>
  <div class="btns"><button id="go" onclick="act('start')">▶ Start</button><button id="st" onclick="act('stop')">⏹ Stop</button></div>
</div>

<!-- VISIT PANEL -->
<div class="panel" id="panel-visit">
  <div class="form">
    <label>Player UID</label>
    <input id="v-uid" type="text" inputmode="numeric" placeholder="e.g. 10609031393">
    <label>Visits (count)</label>
    <input id="v-count" type="number" value="10000" min="1" max="50000">
    <label>Delay per token (sec)</label>
    <input id="v-delay" type="number" value="1.05" step="0.05" min="0" max="5">
    <label>Max accounts (0 = all)</label>
    <input id="v-acc" type="number" value="0" min="0">
    <div class="chk"><input id="v-proxy" type="checkbox"><span>Use proxy list</span></div>
  </div>
  <div class="btns">
    <button id="go2" onclick="sendVisit()">🚀 Send Visits</button>
  </div>
  <div id="msg"></div>
  <div class="grid" style="margin-top:14px">
    <div class="card ok"><div class="lbl">Sent</div><b id="v-sent">0</b></div>
    <div class="card bad"><div class="lbl">Failed</div><b id="v-fail">0</b></div>
  </div>
  <div class="bar"><i id="v-pb"></i></div>
  <div class="row"><span>Job status</span><b id="v-status">—</b></div>
  <div class="row"><span>Region</span><b id="v-region">—</b></div>
  <div class="row"><span>Nickname</span><b id="v-nick">—</b></div>
  <div class="row"><span>Accounts used</span><b id="v-used">0</b></div>
  <div class="row"><span>Time</span><b id="v-time">0s</b></div>
</div>

<script>
const $=i=>document.getElementById(i),n=x=>Number(x||0).toLocaleString('en-US');
let vJob=null,vTarget=0,vTimer=null;

function showTab(t){
  ['auto','visit'].forEach(k=>{
    $('tab-'+k).classList.toggle('active',k===t);
    $('panel-'+k).classList.toggle('show',k===t);
  });
}

async function tick(){
 try{const j=await (await fetch('/auto')).json();
  $('ts').textContent=n(j.total_success);$('tf').textContent=n(j.total_fail);
  $('rs').textContent=n(j.round_success);$('rf').textContent=n(j.round_fail);$('rd').textContent=n(j.round);
  const p=Math.min(100,j.round_target?j.round_success*100/j.round_target:0);$('pb').style.width=p+'%';$('pc').textContent=Math.round(p)+'%';
  $('ac').textContent=n(j.active_tokens);$('er').textContent=j.last_error?('⚠ '+j.last_error):'';
  const c=$('chip');if(!j.on){c.textContent='Stopped';c.className='chip off'}else if(j.running){c.textContent='Running';c.className='chip on'}else{c.textContent='Waiting';c.className='chip wait'}
 }catch(e){$('chip').textContent='Offline';$('chip').className='chip off'}
}
async function act(a){await fetch('/auto/'+a);tick()}

async function sendVisit(){
  const uid=$('v-uid').value.trim();
  if(!/^\\d+$/.test(uid)){ $('msg').textContent='⚠ Enter a valid numeric UID'; return; }
  const count=parseInt($('v-count').value)||10000;
  const delay=parseFloat($('v-delay').value)||1.05;
  const acc=parseInt($('v-acc').value)||0;
  const proxy=$('v-proxy').checked?1:0;
  $('msg').textContent='Starting...';
  $('go2').disabled=true;
  try{
    const r=await fetch(`/send-visit?uid=${uid}&count=${count}&delay=${delay}&accounts=${acc}&proxy=${proxy}&bg=1`);
    const j=await r.json();
    if(j.job_id){
      vJob=j.job_id; vTarget=j.target_visits||count;
      $('msg').textContent='✅ Job queued: '+vJob;
      $('v-status').textContent='starting';
      if(vTimer) clearInterval(vTimer);
      vTimer=setInterval(pollVisit,1500);
    }else{
      $('msg').textContent='❌ '+(j.message||'failed');
      $('go2').disabled=false;
    }
  }catch(e){ $('msg').textContent='❌ '+e; $('go2').disabled=false; }
}

async function pollVisit(){
  if(!vJob) return;
  try{
    const r=await fetch('/status?job_id='+vJob);
    const j=await r.json();
    const sent=j.visits_sent||0, fail=j.failed||0;
    $('v-sent').textContent=n(sent); $('v-fail').textContent=n(fail);
    const p=vTarget?Math.min(100,sent*100/vTarget):0;
    $('v-pb').style.width=p+'%';
    $('v-status').textContent=j.status||'—';
    $('v-region').textContent=j.region||'—';
    $('v-nick').textContent=j.nickname||'—';
    $('v-used').textContent=n(j.accounts_used||0);
    $('v-time').textContent=(j.time_taken_sec||0)+'s';
    if(j.done){
      clearInterval(vTimer); vTimer=null; vJob=null; $('go2').disabled=false;
      $('msg').textContent = j.status==='completed' ? '✅ Completed' : ('❌ '+(j.message||'failed'));
    }
  }catch(e){}
}

tick();setInterval(tick,2000);
</script></body></html>"""


@app.route("/", methods=["GET"])
def dashboard():
    return DASH_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}


from telegram_bot import start_telegram_bot
start_telegram_bot()

if os.environ.get("AUTO_LOOP", "on").lower() not in ("off", "0", "no"):
    start_auto()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)