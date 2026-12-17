import sys
from pathlib import Path

# Make the etl package importable when pytest is started from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
