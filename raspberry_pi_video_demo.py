"""Play a video with a room-controlled black dimming layer."""
from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path
import re
import sys
import subprocess
import time

import cv2
import numpy as np


PROJECT_DIR = Path(__file__).resolve().parent
MODEL_DIR = PROJECT_DIR / "models"
PERSON_MODEL_DIR = MODEL_DIR / "person_detection_mediapipe"
PERSON_MODEL_PATH = PERSON_MODEL_DIR / "person_detection_mediapipe_2023mar.onnx"
FACE_CASCADE_PATH = MODEL_DIR / "haarcascades" / "haarcascade_frontalface_default.xml"
EYE_CASCADE_PATH = MODEL_DIR / "haarcascades" / "haarcascade_eye_tree_eyeglasses.xml"
sys.path.insert(0, str(PERSON_MODEL_DIR))
from mp_persondet import MPPersonDet
from camera_web_preview import CameraWebPreview
from firebase_tv_control import FirebaseTvControl


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, help="video clip to play")
    parser.add_argument("--camera", type=int, default=0, help="USB room-monitor camera index")
    parser.add_argument("--loop", action="store_true", help="loop the clip")
    parser.add_argument("--min-brightness", type=float, default=0.30,
                        help="minimum video brightness while audience is present")
    parser.add_argument("--video-gamma", type=float, default=0.75,
                        help="video gamma below 1 brightens midtones")
    parser.add_argument("--video-contrast", type=float, default=1.20,
                        help="video contrast multiplier above 1 increases contrast")
    parser.add_argument("--sleep-seconds", type=float, default=60.0,
                        help="all visible faces' eyes closed for this long dims to black")
    parser.add_argument("--absence-seconds", type=float, default=60.0,
                        help="no confirmed person for this long dims to black")
    parser.add_argument("--person-threshold", type=float, default=0.5)
    parser.add_argument("--presence-confirmations", type=int, default=3)
    parser.add_argument("--presence-window-seconds", type=float, default=2.0)
    parser.add_argument("--log-interval", type=float, default=1.0,
                        help="seconds between console status logs")
    parser.add_argument(
        "--exposure", type=float, default=None,
        help="manual webcam exposure value (camera-specific)",
    )
    parser.add_argument("--windowed", action="store_true",
                        help="use a normal window instead of fullscreen")
    parser.add_argument("--sensor-max-width", type=int, default=320,
                        help="camera analysis width; keep small for Raspberry Pi 3")
    parser.add_argument("--display-width", type=int, default=None,
                        help="override detected fullscreen display width")
    parser.add_argument("--display-height", type=int, default=None,
                        help="override detected fullscreen display height")
    parser.add_argument("--video-fit", choices=("cover", "contain", "stretch"),
                        default="cover",
                        help="cover fills the screen, contain adds bars, stretch changes aspect ratio")
    parser.add_argument("--web-host", default="0.0.0.0",
                        help="address for the camera preview web server")
    parser.add_argument("--web-port", type=int, default=8000,
                        help="port for the camera preview web server")
    parser.add_argument("--firebase-config", type=Path,
                        default=PROJECT_DIR / "firebase_config.json",
                        help="local Firebase config JSON (kept out of Git)")
    return parser.parse_args()


def room_brightness(frame: object) -> float:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float(gray.mean() * 100.0 / 255.0)


def detect_display_size() -> tuple[int, int]:
    """Read the active X11 screen size, with the common Pi panel as fallback."""
    try:
        result = subprocess.run(
            ["xrandr", "--current"], capture_output=True, text=True,
            timeout=2, check=False,
        )
        match = re.search(r"current\s+(\d+)\s+x\s+(\d+)", result.stdout)
        if match:
            return int(match.group(1)), int(match.group(2))
    except (OSError, subprocess.TimeoutExpired):
        pass
    return 480, 320


def main() -> int:
    args = arguments()
    if args.log_interval <= 0:
        raise SystemExit("--log-interval must be greater than zero")
    if not args.video.is_file():
        raise SystemExit(f"Video file not found: {args.video}")
    if not 0.0 <= args.min_brightness <= 1.0:
        raise SystemExit("--min-brightness must be between 0 and 1")
    if args.video_gamma <= 0 or args.video_contrast <= 0:
        raise SystemExit("--video-gamma and --video-contrast must be greater than zero")
    if ((args.display_width is not None and args.display_width < 160)
            or (args.display_height is not None and args.display_height < 160)):
        raise SystemExit("Display width and height must each be at least 160 pixels")
    if args.sleep_seconds <= 0 or args.absence_seconds <= 0:
        raise SystemExit("Sleep and absence durations must be positive")
    for model_path in (PERSON_MODEL_PATH, FACE_CASCADE_PATH, EYE_CASCADE_PATH):
        if not model_path.is_file():
            raise SystemExit(f"Required model is missing: {model_path}")

    camera = cv2.VideoCapture(args.camera, cv2.CAP_V4L2)
    if not camera.isOpened():
        raise SystemExit(f"Could not open webcam {args.camera}; try --camera 1")
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    for _ in range(4):
        camera.read()

    # Request manual exposure so the camera does not automatically brighten or
    # darken its image as the room/display changes. V4L2 uses 1 for manual mode.
    exposure_mode_set = camera.set(cv2.CAP_PROP_AUTO_EXPOSURE, 1.0)
    exposure_value_set = None
    if args.exposure is not None:
        exposure_value_set = camera.set(cv2.CAP_PROP_EXPOSURE, args.exposure)
    print(
        "Camera auto-exposure disable request: "
        f"{'accepted' if exposure_mode_set else 'not confirmed'}"
        + (
            f"; manual exposure value {'accepted' if exposure_value_set else 'not confirmed'} "
            f"({args.exposure:g})"
            if args.exposure is not None else ""
        ),
        flush=True,
    )

    video = cv2.VideoCapture(str(args.video))
    if not video.isOpened():
        camera.release()
        raise SystemExit(f"Could not open video: {args.video}")

    detector = MPPersonDet(
        modelPath=str(PERSON_MODEL_PATH),
        scoreThreshold=args.person_threshold,
        topK=20,
    )
    face_cascade = cv2.CascadeClassifier(str(FACE_CASCADE_PATH))
    eye_cascade = cv2.CascadeClassifier(str(EYE_CASCADE_PATH))
    if face_cascade.empty() or eye_cascade.empty():
        raise SystemExit("Could not load the included OpenCV face/eye cascades")

    web_preview = CameraWebPreview(args.web_host, args.web_port)
    print(f"Camera preview webpage: {web_preview.start()}", flush=True)
    firebase_control = None
    if args.firebase_config.is_file():
        try:
            firebase_control = FirebaseTvControl(args.firebase_config)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SystemExit(f"Firebase config error: {exc}")
        print(f"Firebase TV control enabled from {args.firebase_config}", flush=True)
    else:
        print(
            f"Firebase TV control disabled; config not found: {args.firebase_config}",
            flush=True,
        )
    detected_width, detected_height = detect_display_size()
    display_width = args.display_width or detected_width
    display_height = args.display_height or detected_height
    print(f"Fullscreen video canvas: {display_width}x{display_height}", flush=True)
    lut_input = np.arange(256, dtype=np.float32) / 255.0
    lut_gamma = np.power(lut_input, args.video_gamma) * 255.0
    video_lut = np.clip(
        (lut_gamma - 127.5) * args.video_contrast + 127.5, 0, 255
    ).astype(np.uint8)

    hits = deque()
    absence_started = time.monotonic()
    all_closed_since = None
    smooth_room_brightness = None
    # Keep the clip visible during startup/presence confirmation. Once the
    # camera confirms presence, switch to the room-based brightness target.
    shown_brightness = 1.0
    paused = False
    last_log = 0.0
    hud_people = 0
    hud_faces = 0
    hud_presence = "WAITING"
    hud_sleep = "OPEN / UNKNOWN"
    print("Demo running. Space: pause/resume video. Q or Esc: quit.", flush=True)
    window_name = "Room Brightness Video Demo"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    if not args.windowed:
        cv2.setWindowProperty(
            window_name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN
        )

    video_frame = None
    try:
        if firebase_control is not None:
            firebase_control.start()
        while True:
            firebase_power = (
                firebase_control.power if firebase_control is not None else True
            )
            if not paused and (firebase_power or video_frame is None):
                ok, video_frame = video.read()
                if not ok and args.loop:
                    video.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    ok, video_frame = video.read()
                if not ok:
                    break

            camera_ok, camera_frame = camera.read()
            if camera_ok:
                now = time.monotonic()
                score = room_brightness(camera_frame)
                smooth_room_brightness = (
                    score if smooth_room_brightness is None
                    else 0.2 * score + 0.8 * smooth_room_brightness
                )

                height, width = camera_frame.shape[:2]
                scale = min(1.0, args.sensor_max_width / width)
                sensor = cv2.resize(
                    camera_frame, (int(width * scale), int(height * scale))
                )
                people = [
                    d for d in detector.infer(sensor)
                    if float(d[-1]) >= args.person_threshold
                ]

                gray = cv2.cvtColor(sensor, cv2.COLOR_BGR2GRAY)
                faces = face_cascade.detectMultiScale(
                    gray, scaleFactor=1.15, minNeighbors=5, minSize=(24, 24)
                )
                # Publish an annotated camera view for browser clients on the
                # same network. Detector boxes are measured on the smaller
                # analysis frame, so scale them back to the captured image.
                camera_preview = camera_frame.copy()
                sx = width / sensor.shape[1]
                sy = height / sensor.shape[0]
                for detection in people:
                    x1, y1, x2, y2 = (int(float(v)) for v in detection[:4])
                    x1, x2 = int(x1 * sx), int(x2 * sx)
                    y1, y2 = int(y1 * sy), int(y2 * sy)
                    cv2.rectangle(camera_preview, (x1, y1), (x2, y2), (0, 220, 0), 2)
                    cv2.putText(camera_preview, "PERSON", (x1, max(20, y1 - 7)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 220, 0), 2,
                                cv2.LINE_AA)
                for x, y, face_width, face_height in faces:
                    fx, fy = int(x * sx), int(y * sy)
                    fw, fh = int(face_width * sx), int(face_height * sy)
                    cv2.rectangle(camera_preview, (fx, fy), (fx + fw, fy + fh),
                                  (255, 180, 0), 2)
                    cv2.putText(camera_preview, "FACE", (fx, max(20, fy - 7)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 180, 0), 2,
                                cv2.LINE_AA)
                eyes_closed_flags = []
                for x, y, face_width, face_height in faces:
                    eye_region = gray[
                        y:y + int(face_height * 0.65), x:x + face_width
                    ]
                    open_eyes = eye_cascade.detectMultiScale(
                        eye_region,
                        scaleFactor=1.1,
                        minNeighbors=4,
                        minSize=(max(6, face_width // 12), max(6, face_width // 12)),
                    )
                    # With a frontal face visible, no detected open eyes is a
                    # rough closed-eye estimate; Haar cascades are less precise
                    # than the MediaPipe landmark model.
                    eyes_closed_flags.append(len(open_eyes) == 0)

                detected = bool(people) or len(faces) > 0
                if detected:
                    hits.append(now)
                while hits and now - hits[0] > args.presence_window_seconds:
                    hits.popleft()
                present = len(hits) >= args.presence_confirmations
                if present:
                    absence_started = None
                elif absence_started is None:
                    absence_started = now

                eyes_closed = bool(eyes_closed_flags) and all(eyes_closed_flags)
                if eyes_closed:
                    if all_closed_since is None:
                        all_closed_since = now
                else:
                    all_closed_since = None
                asleep = (
                    all_closed_since is not None
                    and now - all_closed_since >= args.sleep_seconds
                )
                hud_people = len(people)
                hud_faces = len(faces)
                hud_presence = "YES" if present else "WAIT"
                if asleep:
                    hud_sleep = "SLEEP ESTIMATE"
                elif all_closed_since is not None:
                    hud_sleep = f"EYES NOT SEEN {now - all_closed_since:.0f}s"
                else:
                    hud_sleep = "OPEN / UNKNOWN"
                web_preview.update(camera_preview, {
                    "camera": "online",
                    "tv_power": firebase_power,
                    "tv_power_source": (
                        firebase_control.source if firebase_control is not None
                        else "local auto mode"
                    ),
                    "people": len(people),
                    "faces": len(faces),
                    "presence": hud_presence,
                    "sleep": hud_sleep,
                    "room_brightness": round(smooth_room_brightness, 1),
                })
                absent = (
                    absence_started is not None
                    and now - absence_started >= args.absence_seconds
                )

                if firebase_control is not None and firebase_power:
                    target_brightness = max(
                        args.min_brightness,
                        min(1.0, smooth_room_brightness / 100.0),
                    )
                    mode = "FIREBASE: TV ON"
                elif firebase_control is not None:
                    target_brightness = 0.0
                    mode = "FIREBASE: TV OFF"
                elif asleep or absent:
                    target_brightness = 0.0
                    mode = "SLEEP: DIM TO BLACK" if asleep else "ABSENT: DIM TO BLACK"
                elif present:
                    target_brightness = max(
                        args.min_brightness,
                        min(1.0, smooth_room_brightness / 100.0),
                    )
                    mode = "PRESENT: ROOM-BASED BRIGHTNESS"
                else:
                    target_brightness = shown_brightness
                    mode = "WAITING FOR PRESENCE"

                # Apply the mapped level immediately so the displayed value
                # matches the room-brightness mapping without transition lag.
                shown_brightness = target_brightness

                if now - last_log >= args.log_interval:
                    if asleep:
                        sleep_status = "sleep estimate reached"
                    elif all_closed_since is not None:
                        sleep_status = (
                            f"eyes not visible {now - all_closed_since:.0f}/"
                            f"{args.sleep_seconds:.0f}s"
                        )
                    else:
                        sleep_status = "awake/not confirmed"
                    absence_status = (
                        "present" if present else
                        f"absent {now - absence_started:.0f}/"
                        f"{args.absence_seconds:.0f}s"
                    )
                    print(
                        f"Room={smooth_room_brightness:.1f}/100 | "
                        f"People={len(people)} | Faces={len(faces)} | "
                        f"Presence={absence_status} | Sleep={sleep_status} | "
                        f"Mode={mode} | Video={shown_brightness * 100:.0f}%",
                        flush=True,
                    )
                    last_log = now
            else:
                mode = "CAMERA UNAVAILABLE"
                smooth_room_brightness = smooth_room_brightness or 0.0
                hud_presence = "CAMERA ERROR"
                hud_sleep = "UNAVAILABLE"

            # Fit the clip to the active display canvas.
            canvas = np.zeros((display_height, display_width, 3), dtype=np.uint8)
            video_height, video_width = video_frame.shape[:2]
            if args.video_fit == "stretch":
                fit_scale = min(
                    display_width / video_width,
                    display_height / video_height,
                )
                fitted_width, fitted_height = display_width, display_height
            else:
                scale_fn = max if args.video_fit == "cover" else min
                fit_scale = scale_fn(
                    display_width / video_width,
                    display_height / video_height,
                )
                fitted_width = max(
                    1, int(round(video_width * fit_scale)),
                    display_width if args.video_fit == "cover" else 1,
                )
                fitted_height = max(
                    1, int(round(video_height * fit_scale)),
                    display_height if args.video_fit == "cover" else 1,
                )
            fitted_video = cv2.resize(
                video_frame, (fitted_width, fitted_height),
                interpolation=cv2.INTER_AREA if fit_scale < 1 else cv2.INTER_LINEAR,
            )
            fitted_video = cv2.LUT(fitted_video, video_lut)
            fitted_video = cv2.convertScaleAbs(
                fitted_video, alpha=shown_brightness, beta=0
            )
            if args.video_fit == "cover":
                crop_x = (fitted_width - display_width) // 2
                crop_y = (fitted_height - display_height) // 2
                fitted_video = fitted_video[
                    crop_y:crop_y + display_height,
                    crop_x:crop_x + display_width,
                ]
                canvas[:, :] = fitted_video
            else:
                offset_x = (display_width - fitted_width) // 2
                offset_y = (display_height - fitted_height) // 2
                canvas[
                    offset_y:offset_y + fitted_height,
                    offset_x:offset_x + fitted_width,
                ] = fitted_video

            output = canvas if firebase_power else np.zeros_like(canvas)
            cv2.imshow(window_name, output)

            key = cv2.waitKey(1 if not paused else 30) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord(" "):
                paused = not paused
    finally:
        camera.release()
        video.release()
        cv2.destroyAllWindows()
        web_preview.close()
        if firebase_control is not None:
            firebase_control.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
