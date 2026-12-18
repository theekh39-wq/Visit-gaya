# Royal Visit API - safe fixed diagnostic build

This build fixes local file paths, timeout handling, HTTP error reporting,
and protobuf parsing flow.

It intentionally performs only ONE upstream request per API call. It does
not generate hundreds/thousands of automated visits or retry until a target
count is reached.

Before deployment:
1. Copy your own `token_ind.json` beside `app.py`.
2. Keep the token file private.
3. Deploy with the included `vercel.json`.
4. Test `/health`, then `/IND/<UID>`.

Example:
`/health`
`/IND/123456789`

If the upstream server rejects the request, the API reports the HTTP status
without exposing token data.
