# Stage 5 — Camera, Measure, sensors and dialogs

Built on the successful stage 4 branch. Do not reduce capture resolution, frame-rate limits, effects or alter previous optimizations. First change: exact YUV rotation with reusable strips, preserving every pixel including interleaved chroma and padded rows. CI runs all stage 4 checks plus the real camera copy helper against independent reference and previous implementation. Timing is a host microbenchmark, not phone camera FPS or end-to-end delay.

Measure remains unverified. Stock ARKit needs world tracking, calibrated intrinsics, camera/IMU timing and a real guest test. Existing CameraClock and CoreMotion transport are prerequisites, not an ARKit implementation. Do not manufacture poses or distances.
