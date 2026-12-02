import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'vendor'))
from faster_whisper import WhisperModel
WhisperModel('base.en', device='cpu', compute_type='int8', download_root=str(ROOT / 'models'))
print('Local English speech model ready.')
