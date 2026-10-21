# Known limitations

This file tracks deliberate simplifications and open gaps for Demo 1. See #15.

## Data tier / schema (#9)

- Zones are drawn as frame fractions (0..1), not ground coordinates. Demo 1 has no camera pose, so the spec's PostGIS ground polygons are deferred to a later phase.
- `config/demo-event.json` contains a placeholder restricted-zone polygon for the Okutama-Action clip. Real polygons come from the footage labelling in #6.
- `event.map_image_ref` is empty until the dashboard map asset is added in #11.
- No `user` table yet; local supervisor login in #10 validates against env vars and `decided_by` stores the JWT subject string.

## API (#10)

- One supervisor account, set in `.env`. No user table or Supabase Auth yet; `decided_by` stores the supervisor's email.
