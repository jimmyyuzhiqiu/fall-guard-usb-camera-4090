# Third-party components and assets

The MIT License in this repository applies only to original Fall Guard code,
documentation, and project-created interface assets. It does not relicense any
dataset, pretrained checkpoint, container image, or upstream dependency.

## VideoMAE checkpoint

The tested deployment uses this external checkpoint; it is not distributed in
the repository:

- Publisher: `yadvender12`
- Model: `videomae-base-finetuned-kinetics-finetuned-fall-detect`
- Source: https://huggingface.co/yadvender12/videomae-base-finetuned-kinetics-finetuned-fall-detect
- Revision tested: `0468eaca8465f45e26c365bafbee4348bceafb0d`
- `model.safetensors` SHA-256: `a0282d783ef616ac0bdf2cd1256bfee6b94c4bea33c1a2ad1b5061be6dfae47b`
- Upstream license label: CC BY-NC 4.0

The upstream card does not identify its fine-tuning dataset. Obtain the model
from its publisher, review its current terms, and do not assume the repository's
MIT License grants commercial rights to the checkpoint.

## Evaluation dataset

The local QA report references the Multiple Cameras Fall Dataset. Its public
listing does not establish a standard open redistribution license for the
video. Dataset-derived clips and frames are therefore excluded from this
repository. Users must obtain the dataset independently and comply with the
publisher's terms.

- Original dataset page: https://www.iro.umontreal.ca/~labimage/Dataset/
- Public mirror referenced during local testing: https://www.kaggle.com/datasets/soumicksarker/multiple-cameras-fall-dataset

## Runtime dependencies

Docker images and package dependencies retain their upstream licenses. Major
runtime projects include PyTorch, Hugging Face Transformers, FastAPI, OpenCV,
FFmpeg, MediaMTX, Bark Server, ntfy, React, Vite, Nginx, and Cloudflare Tunnel
(`cloudflared`; container tag tested: `2026.7.3`). Their code and images are
not relicensed by this project.
