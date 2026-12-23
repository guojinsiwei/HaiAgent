#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
test "$(pwd -P)" = /mnt/data3/surf3/dr-five25-20261219/longnew
test ! -e xv6-image.id
test -s toolchain/debs/SHA256SUMS
base='sha256:c6cb46287d05e5ff18acaded2ec4710cb4df86287ed9e93d8681fc54cbe1612a'
test "$(docker image inspect --format '{{.Id}}' delta-five-longcli:20261217-ready)" = "$base"
docker build --network none --pull=false --iidfile xv6-image.id --tag dr-longcli-xv6:20261219 \
  --file Dockerfile toolchain/debs
test "$(docker image inspect --format '{{.Id}}' delta-five-longcli:20261217-ready)" = "$base"
docker run --rm --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=256m,mode=1777 \
  --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
  -w /tmp "$(cat xv6-image.id)" bash -ec '
echo "int main(void){return 0;}" | riscv64-linux-gnu-gcc -nostdlib -ffreestanding -x c -c -o probe.o -
riscv64-linux-gnu-ld -e main -o probe.elf probe.o
timeout 2 qemu-system-riscv64 -machine virt -bios none -nographic -kernel probe.elf || test "$?" = 124
'
