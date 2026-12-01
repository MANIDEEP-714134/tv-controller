# Raspberry Pi Room Brightness Video Demo

This program plays a local video on the Pi display and composites a black dimming layer onto the video frames. A USB webcam estimates room brightness, detects people and faces, and estimates sustained eye closure. It does not change the Raspberry Pi desktop brightness.

## Hardware and OS

- Raspberry Pi 3 with 64-bit Raspberry Pi OS desktop.
- 3.5-inch display configured as the Pi desktop display.
- USB webcam aimed at the audience.
- A video clip. The repository includes `demo.mp4` for a first run; you can also supply your own local clip.

MediaPipe's current Linux ARM64 wheel requires 64-bit ARM Linux. Check that `uname -m` prints `aarch64`; a 32-bit `armv7l` OS is not supported by the included pip installation path. See [MediaPipe releases on PyPI](https://pypi.org/project/mediapipe/).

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
ls -l models/face_landmarker/face_landmarker.task
```

## Run

Run the included sample from the graphical desktop:

```bash
cd ~/RaspberryPiRoomVideo
./run_demo.sh
```

To use another clip, pass its path and options, for example `./run_demo.sh ~/my-video.mp4 --camera 0 --loop`.

The display opens fullscreen by default. Press **Q** or **Esc** in the video window to quit; press **Space** to pause or resume. Console logs show room brightness, person and face counts, presence, sleep status, and displayed video brightness.

For a short demonstration run, use shorter timers:

```bash
./run_demo.sh ~/demo.mp4 --camera 0 --loop --sleep-seconds 10 --absence-seconds 20
```

Use `--camera 1` if the webcam is camera index 1. Add `--windowed` to avoid fullscreen. Camera manual exposure is requested using the V4L2 manual-mode setting; support and exposure values vary by webcam. `--exposure VALUE` requests a camera-specific manual exposure value.

## Behavior

- Confirmed audience presence maps measured room brightness to video brightness. The default range is 25% to 100%; adjust the lower end with `--min-brightness`.
- If no person is confirmed for `--absence-seconds`, the clip image fades to black.
- If all visible faces keep both eyes closed for `--sleep-seconds`, the clip image fades to black.
- Detection and brightness are estimates from the webcam image. Keep the camera aimed at viewers and out of direct light.

The included OpenCV Zoo person detector helper and model have their license in `models/person_detection_mediapipe/LICENSE`. The face landmarker task model is from MediaPipe Tasks.
# tv-controller
