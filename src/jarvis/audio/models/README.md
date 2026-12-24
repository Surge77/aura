# Vendored model

`silero_vad_16k_op15.onnx` is the 16 kHz Silero voice activity detector, copied unchanged from the
`silero-vad` 6.3 wheel on PyPI. It is vendored because that package requires PyTorch, which Jarvis
does not need to run a 1.2 MB ONNX file.

- Source: <https://github.com/snakers4/silero-vad>, MIT ([license](LICENSE.silero-vad))
- SHA-256: `59892301a48e373121ff29ef512598b4e5ff7ebba1a461e05d490fb3c21b354b` (checked by a test)
