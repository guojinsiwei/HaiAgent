"""The additive harness and native JZ share one deterministic syntax adapter."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'yz_source'))
from python.protocol_normalization import (decode_object, normalize_plan,
                                           normalize_gui_aliases, normalize_typed_action)
