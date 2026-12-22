#!/usr/bin/env bash
# Downloads the pose models into backend/models/rtmpose/ (not committed: ~92 MB; +101 MB with WITH_YOLOX_M=1).
# Source: the rtmlib author's Hugging Face mirror of the OpenMMLab ONNX exports
# (download.openmmlab.com was too slow: ~30 KB/s).
# Run from the repo root:  bash backend/models/download_models.sh
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p rtmpose && cd rtmpose
BASE=https://huggingface.co/Tau-J/RTMPose/resolve/main/rtmposev1/onnx_sdk

fetch() {  # $1 = zip name without .zip, $2 = output .onnx name
  [ -f "$2" ] && { echo "have $2"; return; }
  curl -sSL -o "$1.zip" "$BASE/$1.zip"
  "${PYTHON:-python}" -c "import zipfile,sys;zipfile.ZipFile(sys.argv[1]).extractall('tmp')" "$1.zip"
  mv tmp/*/*/*/end2end.onnx "$2"
  rm -rf tmp "$1.zip"
  echo "got $2"
}

fetch yolox_s_8xb8-300e_humanart-3ef259a7 yolox_s_humanart.onnx
# optional, slower detector (python -m pipeline.pose ... --detector m):
if [ "${WITH_YOLOX_M:-0}" = "1" ]; then
  fetch yolox_m_8xb8-300e_humanart-c2c7a14a yolox_m_humanart.onnx
fi
fetch rtmpose-m_simcc-body7_pt-body7-halpe26_700e-256x192-4d3e73dd_20230605 rtmpose_m_halpe26_256x192.onnx
