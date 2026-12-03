# Raspberry Pi Room Brightness Video Demo

This program plays a local video on the Pi display and composites a black dimming layer onto the video frames. A USB webcam estimates room brightness, detects people and faces, and estimates sustained eye closure. It does not change the Raspberry Pi desktop brightness.

## Hardware and OS

- Raspberry Pi 3 with 64-bit Raspberry Pi OS desktop.
- 3.5-inch display configured as the Pi desktop display.
- USB webcam aimed at the audience.
- A video clip. The default launcher downloads the shared Google Drive demo once, saves it locally, then plays the local copy. You can also supply your own local clip.

The Google Drive file must be shared as **Anyone with the link – Viewer** for the Pi to download it.

The included detector uses OpenCV only so it can run on the Raspberry Pi 3's CPU. A 64-bit Raspberry Pi OS desktop is required by the included installation script.

## Install on the Pi

On the Pi, clone this repository into your home folder, then run the one-step setup script:

```bash
git clone https://github.com/MANIDEEP-714134/tv-controller.git ~/RaspberryPiRoomVideo
cd ~/RaspberryPiRoomVideo
chmod +x setup_pi.sh run_demo.sh
./setup_pi.sh
```

Check architecture and required model files:

```bash
uname -m
ls -l models/person_detection_mediapipe/mp_persondet.py
ls -l models/person_detection_mediapipe/person_detection_mediapipe_2023mar.onnx
ls -l models/haarcascades/haarcascade_frontalface_default.xml
ls -l models/haarcascades/haarcascade_eye_tree_eyeglasses.xml
```

## Run

### Firebase TV control

The app can read `tvControl/power` and `schedule` from Firebase Realtime Database. `firebase_config.json` is included in Git with the database URL and no secret. If you already created an untracked `firebase_config.json` on the Pi, preserve it before pulling this update:

```bash
cd ~/RaspberryPiRoomVideo
if [ -f firebase_config.json ]; then mv firebase_config.json firebase_config.private.json; fi
git pull origin main
```

The database URL is already set in `firebase_config.json`. If Firebase requires authentication, put the token in the ignored local-only `firebase_config.private.json`:

```json
{
  "auth_token": "YOUR_FIREBASE_ID_TOKEN"
}
```

`firebase_config.private.json` is ignored by Git. Do not put tokens or service-account keys in the committed config. If the database rules allow reads at `tvControl` and `schedule`, no token is needed. The Pi polls the values every 5 seconds. `tvControl/power` turns the video display on or off; scheduled `on`/`off` entries use the Pi's local time and repeat daily. When a schedule event fires, the Pi writes the resulting state to `tvControl/power` so the Firebase control stays in sync; the database must allow the Pi to write that field. A manual change to `tvControl/power` overrides the current scheduled state until the next scheduled event. Without a valid schedule, `tvControl/power` is used directly. With `brightnessMode: "manual"`, `tvControl/brightness` sets video brightness from 0–100%. With `brightnessMode: "auto"`, the room camera sets brightness using the direct room-light mapping with a 30% floor. Firebase ON overrides the camera's absence/sleep cutoff; OFF pauses the clip and shows a black screen. This does not electrically power down the display panel.

If Firebase returns `Permission denied`, the database rules/token do not permit a read. Do not put a service-account private key or database secret in this file or in Git.

Run the included sample from the graphical desktop:

```bash
cd ~/RaspberryPiRoomVideo
./run_demo.sh
```

To use another clip, pass its path and options, for example `./run_demo.sh ~/my-video.mp4 --camera 0 --loop`.

The video opens fullscreen on the active display resolution with no on-screen status text. By default, it fills the screen and is cropped to fit while preserving its aspect ratio; use `--video-fit contain` to show the full frame with bars, or `--video-fit stretch` to fill without cropping (the image may look distorted). If screen-size detection is unavailable, the program uses 480×320; override this with `--display-width` and `--display-height`. The program also starts a camera preview webpage on port 8000, with live person and face boxes plus detection status. Open the printed webpage address on a phone or computer connected to the same Wi-Fi as the Pi. If needed, find the Pi's address with `hostname -I` and visit `http://PI_IP:8000/` (replace `PI_IP` with the address shown). Press **Q** or **Esc** in the video window to quit; press **Space** to pause or resume. Console logs show room brightness, person and face counts, presence, sleep status, and displayed video brightness.

For an existing Pi clone, pull the updated launcher and install its downloader:

```bash
cd ~/RaspberryPiRoomVideo
git pull origin main
.venv/bin/python -m pip install -r requirements.txt
./run_demo.sh
```

The clip is cached as `drive_demo.mp4`; later runs reuse it without downloading again. To download the Drive file again, run `REFRESH_DRIVE_VIDEO=1 ./run_demo.sh`.

For a short demonstration run, use shorter timers:

```bash
./run_demo.sh ~/demo.mp4 --camera 0 --loop --sleep-seconds 10 --absence-seconds 20
```

Use `--camera 1` if the webcam is camera index 1. Add `--windowed` to avoid fullscreen. Camera manual exposure is requested using the V4L2 manual-mode setting; support and exposure values vary by webcam. `--exposure VALUE` requests a camera-specific manual exposure value.

## Behavior

- Without Firebase control, confirmed audience presence maps measured room brightness directly and immediately to video brightness, with a 30% floor: room 100% → video 100%, room 30% → video 30%, and room below 30% → video 30%. Adjust the floor with `--min-brightness` if needed.
- Without Firebase control, no confirmed person for `--absence-seconds` or sustained eye closure for `--sleep-seconds` fades the clip to black. With Firebase configured, Firebase power is the master control and `power: true` overrides those camera cutoffs.
- Detection and brightness are estimates from the webcam image. Keep the camera aimed at viewers and out of direct light.

The included OpenCV Zoo person detector helper and model have their license in `models/person_detection_mediapipe/LICENSE`. Face and open-eye detection use the included OpenCV Haar cascade files. The sleep signal is an estimate: when a face is visible but the eye detector sees no open eyes continuously for the configured timer, the video fades to black. This can also happen if the face is turned, obscured, or poorly lit, so keep the webcam close and aimed at the audience.
# tv-controller
