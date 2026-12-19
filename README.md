# Royal Visit API — diagnostic build

This package performs one profile request per API call. It does not run bulk
visits, loop until a target count, or retry automatically.

## Deploy
1. Upload the project files to your Python host.
2. Set environment variable `FF_TOKEN_IND` to your own valid India-region JWT.
   Do not paste JWTs into public chats or commit them to a ZIP/repository.
3. Install dependencies from `requirements.txt`.
4. Start with: `gunicorn app:app`
5. Test `/health`, then `/IND/<UID>`.

Other region variables: `FF_TOKEN_BR` for BR/US/SAC/NA and `FF_TOKEN_BD`
for other regions. The package intentionally contains no live JWT.

## Routes
- `/` service information
- `/health` health check
- `/<REGION>/<UID>` one profile lookup/request

A successful deployment still depends on a currently valid token, supported
upstream endpoint/protocol, and host network access. The API cannot refresh
expired JWTs automatically.
