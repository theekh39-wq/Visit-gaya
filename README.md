# KSA ID Visit API — OB56 compatibility build

Endpoints:
- `GET /health`
- `GET /info?uid=PLAYER_UID&region=IND`

This build updates the profile request to the OB56 settings taken from the supplied OB56 Like API source:
- ReleaseVersion OB56
- OB56 UID request protobuf fields (`krishna_`, `teamXdarks`)
- OB56 AES key/IV
- OB56 regional profile endpoints and request headers

The API preserves the existing JSON response shape: `uid`, `nickname`, `region`, `level`.

IMPORTANT:
- Replace the region token JSON files with valid OB56 JWT tokens before deployment.
- The supplied OB56 Like API response schema explicitly contains UID, nickname and likes, but does not declare Level or PlayerRegion. This build keeps the previous Level/Region protobuf field numbers as an extended parser. Level is returned as `N/A` if the OB56 server response does not include it.
- Live server compatibility has not been verified from this environment.
