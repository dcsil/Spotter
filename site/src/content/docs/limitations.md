---
title: Known limitations
description: Deliberate simplifications and open gaps in the Spotter beta.
---

This is the public list of what the beta does not do yet. It is the same set of gaps the project tracks internally, written so you can read it without the source.

## Not in the beta

- Spotter runs from source with Docker Compose. There is no installer or packaged desktop app.
- Alerts only appear in the dashboard. Nothing is sent by text, email, or push notification.
- The dashboard shows one event, chosen when that build is made. Past events and their alerts cannot be browsed from it.
- There is no error tracking, and nobody is notified when a component stops. The deployed API logs to CloudWatch. The worker and the drone adapter log to their own terminal.

## Zones and the map

- Seeded zones are drawn as fractions of the video frame. Zones a supervisor draws on the satellite map are outlines on the ground, stored as JSON. Those ground outlines are the ones that follow the ground when the drone moves.
- The demo event's restricted-zone polygon is a placeholder. Real polygons come from labelling the footage.
- The event's map image field is unused. Maps belong to a video session. If none was uploaded, the dashboard uses a bundled sample.
- There is no application user table. Sign-in is handled by Supabase Auth, and a decision records that user's id.

## Crowding and site maps

- Placeholder landmarks on the sample maps copy frame positions onto the map. They are not real ground positions. Real placement needs an uploaded site map and an alignment.
- A site map uploaded without an alignment shows the photo and the border, but no alert dots, until an alignment is uploaded. The previous alignment is dropped, because its landmarks belonged to the old image.
- An alignment is fixed for a video session. It stays accurate while the drone hovers in one spot. A drone that moves needs a camera pose, or a new alignment per frame.
- Crowding is counted for the zone as a whole, with no time window. A crowd the supervisor dismissed stays dismissed while the zone remains over capacity, even if the crowd grows. Zone breaches already worked this way per tracked person.
- The people count and the map point are the latest detection. Older values stay only on the detection records.
- The sample maps are bundled with the dashboard, so changing one needs a new dashboard build. Uploaded site maps do not.
- Saving a detection locks the zone before the snapshot is uploaded. If snapshot storage hangs, later detections for that zone wait behind it.

## Accounts and the API

- Supervisors are the email addresses configured for the venue. Other accounts cannot call supervisor endpoints. Broader organization and event roles are not implemented.
- Login returns an access token. There is no refresh or logout endpoint. Sign in again when it expires.
- Token checks use Supabase's asymmetric signing keys. The older shared-secret signing is not supported. Tokens already issued stay valid until they expire, unless the signing keys are revoked.
- Snapshot storage is separate from the database. Pointing the database at Supabase does not move the JPEG files.

## Dashboard

- The site map is the reference frame a supervisor uploaded for that video session, with the monitored border drawn by hand, or a sample image when none was uploaded. It is a fixed picture. It does not show where the drone is. Map dots stay in the right place only while the camera is near the pose used for the alignment.
- The border, and the GPS and altitude read from the drone's subtitle file, are stored as given. The border is in image fractions, not ground coordinates. Our drones' subtitle files have no gimbal angles, so a ground outline cannot be computed from them.
- If the live stream does not start from the same view as the reference frame, alert dots land in the wrong place until the alignment is redone.
- Real map dots need a ground position from the worker. Without one, the dashboard uses the zone's own pin.
- The dashboard stores the login token in session storage and does not refresh it.
- The alert feed polls about every 1.5 seconds. It does not push.

## Detection

- The default model finds no people in straight-down footage. Straight-down crowds need a fine-tune whose weights are not published with the beta.
- The detector is Ultralytics YOLO, which is AGPL-3.0, so Spotter is too. A closed-source build would need an Ultralytics licence or a differently licensed model.
- Frame-outline zones drift when the drone moves. Ground zones need a drone pose under about 3 seconds old. Without one they are not watched, and the worker logs that once per zone.
- A ground zone is only watched where the camera sees the ground. The part outside the view, above the horizon, or beyond 1 km is not. The snapshot outline uses the pose at the time of the alert, so edges behind the camera are left out.
- Zone edits and deletes reach the worker within about 2 seconds. Deleting a zone keeps it in the database, because incidents refer to it. A seeded zone that a supervisor deleted stays deleted when the API is seeded again.
- Restarting the API resets the name, type, and capacity of seeded zones to the demo event. A zone drawn on the map is never touched by that reset.
- The footage simulator's stations all face north, except one station whose heading was measured against satellite imagery. Ground zones drawn from the other stations are only as accurate as that north-facing guess. Ground zones belong to a video session, not to a station.
- Zone outlines on the live video use the drone's latest telemetry, about once a second, and the same flat-ground model as the worker. The video lags the telemetry by a fraction of a second, so outlines trail slightly while the drone moves and sit still in a hover. Zones on a hill or a roof are off. The "Zones on video" checkbox hides the overlay.
- Live video reaches the dashboard over HLS, which adds delay, so the picture lags the real scene and the alert. On one Mac, with the footage simulator at 1080p and the media server running natively, the player sat about 0.6 seconds behind the live edge. Encoding and the WebRTC hop were not timed separately, so expect roughly 1 second end to end on a laptop. Over a real radio link and the internet it will be higher, and that has not been measured. After the simulator stopped, the stream was back about 4 seconds after it restarted. After the media server restarted, about 4 seconds. With no stream the dashboard shows a status message, not a clip.
- Zone outlines are checked for crossing edges and a 1 m² minimum, not for overlap. Overlapping zones each raise their own alert.
- When the model is slower than the stream, frames are skipped, so a very short breach can be missed.
- A person who is lost and found again gets a new track id and can alert again. This still happens, more when the worker is slow or the stream just reconnected.
- The capture time is when the frame reached the worker, not when the drone filmed it, so the measured alert latency leaves out the drone-to-worker delay.
- If the API is down for more than about a minute, detections from that time are logged but not delivered.

## Evaluation

- Recall is measured on 16 hand-labelled breach windows across 4 clips, so it is a small sample.
- In file mode the capture time is when the worker read the frame, so that latency is not comparable to a live stream.
- Display latency only covers incidents a supervisor actually opened. It is empty until someone runs that session.
- An evaluation run writes real incidents into the deployed database under its own event id. The dashboard filters by event, so they stay out of the supervisor feed, but nothing deletes them automatically.

## Map from the drone's pose

- The ground is assumed flat, at the height of the takeoff point. On a slope, or if the drone launched from a roof or a hill, alerts land short of or past the real spot, by roughly the height difference times how far out the camera is looking.
- Altitude is height above takeoff, not above the ground under the drone. Take off from the field you are watching.
- Telemetry arrives about once a second and is not matched to video frames. Positions are right in a hover and loose while the drone flies or turns. A pose older than 3 seconds is dropped.
- The camera's field of view comes from configuration, by drone model. The Mini 4 Pro's 64 degrees was measured on three straight-down hovers by matching landmarks to the satellite map. The manufacturer's figure works out to 69.7 degrees, which put points near the frame edge up to 8.5 m off. A drone model that is not listed gets no ground positions.
- Gimbal yaw is treated as a compass bearing. If a real drone reports it relative to the nose, the map turns with the drone. The first hover will show that.
- There is no lens-distortion model. Points near the frame corners can be off by a few percent of their distance.
- Only live streams use the pose. Replayed files keep the site map and its four-point alignment. A clip replayed through the media server looks like a live stream, so pose placement has to be turned off for it, or those alerts get the pose of whatever drone owns that session.
- The dashboard draws the camera footprint for 16:9 video, which is what the Mini 4 Pro streams. The worker uses the real frame shape, so with other shapes the outline and the pins disagree near the top and bottom edges.
- Breaches are placed at the bottom centre of the person's box, crowds at the average of their feet. A person partly hidden at the frame edge is placed by the visible part.
- The map loads Esri World Imagery, so it needs internet access. The imagery can be a few years old.

## Drone adapter

- It has only been run against the WildBridge simulator. No real drone has been flown by it, and video from a real phone into the media server is untested.
- The adapter runs on a laptop on the same network as the phone running WildBridge. Running it on the phone, so a drone can work over cellular with no laptop, needs a fork of that app.
- WildBridge cannot be told over its API where to send video. The drone name and the video server are set by hand in the app. The adapter only checks them and warns.
- Safety limits are an altitude ceiling (120 m in the API, and it can be set lower in the adapter), a radius from the home point (500 m by default), and an arrival timeout. There is no venue fence polygon.
- Altitude is metres above the takeoff point, as the drone flies it, not above the ground under the drone or above sea level.
- Tasks fly in a straight line. There is no route around obstacles, and whether the drone's own obstacle avoidance stays on has not been checked on the Mini 4 Pro.
- Take-off, landing, and return-to-home stay with the pilot. The adapter only flies a drone that is already in the air.
- Stations and tasks are API calls only. The dashboard has no controls for them yet.
- One shared key covers every adapter. Any adapter with it can report for any registered drone.
- WildBridge is unmaintained. Its successor is under a license that is not usable in production until 2028, so a fork would have to be maintained by the team.
