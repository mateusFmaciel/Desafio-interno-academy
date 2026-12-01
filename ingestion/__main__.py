"""Ponto de entrada: `python -m ingestion` (é o comando do Cloud Run Job)."""

import sys

from ingestion.cli import main

sys.exit(main())
