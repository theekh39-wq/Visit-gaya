# OB56 Visit API update

Changed:
- OB55 ReleaseVersion updated to OB56.
- UID request protobuf switched to the OB56 fields `krishna_` and `teamXdarks`.
- AES-CBC key/IV switched to the values used by the supplied OB56 Like API source.
- Region endpoint mapping aligned with the supplied OB56 Like API source.
- Profile request headers aligned with its OB56 `GetPlayerPersonalShow` request.
- Existing `/info` response fields remain `uid`, `nickname`, `region`, `level`.

Preserved:
- Existing token JSON filenames and their contents.
- Existing `/health` and `/info` route names.
- Existing requirements and Vercel routing.

Important:
- Token JSON files were preserved from the OB55 Visit API upload. They must contain valid OB56 JWTs before this service is deployed.
- The supplied OB56 Like API's `like_count.proto` defines UID, nickname and likes only. This Visit API retains the old Level/Region field numbers as a compatibility parser; whether OB56 server responses still populate Level/Region must be confirmed by a live request.
- No live Garena request was performed during this build.
