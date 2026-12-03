# Raspberry Pi Room Brightness Video Demo

This program plays a local video on the Pi display and composites a black dimming layer onto the video frames. A USB webcam estimates room brightness, detects people and faces, and estimates sustained eye closure. It does not change the Raspberry Pi desktop brightness.

## Hardware and OS

- Raspberry Pi 3 with 64-bit Raspberry Pi OS desktop.
- 3.5-inch display configured as the Pi desktop display.
- USB webcam aimed at the audience.
- A video clip. The repository includes `demo.mp4` for a first run; you can also supply your own local clip.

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

Run the included sample from the graphical desktop:

```bash
cd ~/RaspberryPiRoomVideo
./run_demo.sh
```

To use another clip, pass its path and options, for example `./run_demo.sh ~/my-video.mp4 --camera 0 --loop`.

The display opens fullscreen on a 320×480 portrait canvas by default. The video fills the screen and is cropped to fit while preserving its aspect ratio; use `--video-fit contain` to show the full frame with bars, or `--video-fit stretch` to fill without cropping (the image may look distorted). Change the canvas with `--display-width` and `--display-height` if the panel is rotated differently. The large status readout is over a translucent panel in the top-left corner. The program also starts a camera preview webpage on port 8000, with live person and face boxes plus detection status. Open the printed webpage address on a phone or computer connected to the same Wi-Fi as the Pi. If needed, find the Pi's address with `hostname -I` and visit `http://PI_IP:8000/` (replace `PI_IP` with the address shown). Press **Q** or **Esc** in the video window to quit; press **Space** to pause or resume. Console logs show room brightness, person and face counts, presence, sleep status, and displayed video brightness.

For a short demonstration run, use shorter timers:

```bash
./run_demo.sh ~/demo.mp4 --camera 0 --loop --sleep-seconds 10 --absence-seconds 20
```

Use `--camera 1` if the webcam is camera index 1. Add `--windowed` to avoid fullscreen. Camera manual exposure is requested using the V4L2 manual-mode setting; support and exposure values vary by webcam. `--exposure VALUE` requests a camera-specific manual exposure value.

## Behavior

- Confirmed audience presence maps measured room brightness directly and immediately to video brightness, with a 30% floor: room 100% → video 100%, room 30% → video 30%, and room below 30% → video 30%. Adjust the floor with `--min-brightness` if needed.
- If no person is confirmed for `--absence-seconds`, the clip image fades to black.
- If all visible faces keep both eyes closed for `--sleep-seconds`, the clip image fades to black.
- Detection and brightness are estimates from the webcam image. Keep the camera aimed at viewers and out of direct light.

The included OpenCV Zoo person detector helper and model have their license in `models/person_detection_mediapipe/LICENSE`. Face and open-eye detection use the included OpenCV Haar cascade files. The sleep signal is an estimate: when a face is visible but the eye detector sees no open eyes continuously for the configured timer, the video fades to black. This can also happen if the face is turned, obscured, or poorly lit, so keep the webcam close and aimed at the audience.
# tv-controller
