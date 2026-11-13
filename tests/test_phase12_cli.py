import json

from test_cli import invoke


def test_quality_empty_dataset_returns_nonzero_and_json(tmp_path):
    result = invoke(['quality', '--symbol', 'BTCUSDT', '--timeframe', '1h',
                     '--start', '2025-01-01', '--end', '2025-01-01T03:00:00Z', '--json'], tmp_path)
    assert result.returncode == 3
    report = json.loads(result.stdout)
    assert report['missing_count'] == 3
    assert report['complete'] is False


def test_snapshots_empty_json(tmp_path):
    result = invoke(['snapshots', '--json'], tmp_path)
    assert result.returncode == 0
    assert json.loads(result.stdout) == []


def test_disallow_naive_datetime(tmp_path):
    result = invoke(['quality', '--symbol','BTCUSDT','--timeframe','1h',
                     '--start','2025-01-01T00:00:00','--end','2025-01-02T00:00:00Z'], tmp_path)
    assert result.returncode != 0
    assert 'UTC' in result.stderr
