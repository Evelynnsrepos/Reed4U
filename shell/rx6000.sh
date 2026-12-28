# RX 6000 cards (gfx103x) run ROCm's gfx1030 code, but most aren't on its list; newer cards must not get this
if grep -qs "gfx_target_version 1003" /sys/class/kfd/kfd/topology/nodes/*/properties; then
  export HSA_OVERRIDE_GFX_VERSION="${HSA_OVERRIDE_GFX_VERSION:-10.3.0}"
fi
