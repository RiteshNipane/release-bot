"""History must represent successful public delivery, not queued or rejected drafts."""

from bot import ai, approval, discord, pipeline, state, telegram
from test_delivery import CONFIG, VIDEO, setup, fail


def test_auto_history_once(setup):
    path, *_ = setup
    history = state.history_path(path)
    assert pipeline.run(CONFIG, 'public', path=path) == 0
    assert pipeline.run(CONFIG, 'public', path=path) == 0
    [row] = state.load_history(history)
    assert row['video_id'] == VIDEO.id
    assert row['title'] == VIDEO.title and row['link'] == VIDEO.link
    assert row['platforms'] == ['discord', 'telegram']
    assert row['kind'] == 'video' and row['tone'] == 'hype'
    assert row['announcement'] == 'Watch <this> & enjoy.'
    assert row['ai_fallback'] is False
    assert row['hashtags'] == ['#rock', '#music', '#new']


def test_manual_history_only_after_approval(setup):
    path, *_ = setup
    history = state.history_path(path)
    assert pipeline.run(CONFIG, 'public', mode='manual', path=path) == 0
    assert not history.exists()
    queue = path.with_name('pending.json')
    [key] = state.load_pending(queue)
    assert approval.approve(key, path=queue) == 0
    assert approval.approve(key, path=queue) == 1
    assert len(state.load_history(history)) == 1


def test_rejected_and_bootstrapped_not_logged(setup):
    path, *_ = setup
    assert pipeline.run(CONFIG, 'public', mode='manual', path=path) == 0
    queue = path.with_name('pending.json')
    [key] = state.load_pending(queue)
    assert approval.reject(key, queue) == 0
    assert pipeline.bootstrap(CONFIG, path) == 0
    assert not state.history_path(path).exists()


def test_partial_fallback_history(setup, monkeypatch):
    path, *_ = setup
    monkeypatch.setattr(ai, 'announce', fail)
    monkeypatch.setattr(telegram, 'send', fail)
    assert pipeline.run(CONFIG, 'public', path=path) == 1
    [row] = state.load_history(state.history_path(path))
    assert row['platforms'] == ['discord'] and row['ai_fallback'] is True
    assert row['announcement'].startswith('New video: ')


def test_total_failure_not_logged(setup, monkeypatch):
    path, *_ = setup
    monkeypatch.setattr(discord, 'send', fail)
    monkeypatch.setattr(telegram, 'send', fail)
    assert pipeline.run(CONFIG, 'public', path=path) == 1
    assert not state.history_path(path).exists()


def test_dry_run_preserves_existing_history(setup):
    path, public, *_ = setup
    history = state.history_path(path)
    history.write_text('[]\n')
    before = history.read_bytes()
    assert pipeline.run(CONFIG, '', dry_run=True, path=path) == 0
    assert history.read_bytes() == before and not public


def test_history_write_failure_does_not_repost(setup, monkeypatch):
    path, public, *_ = setup
    def fail_history(*args):
        raise state.StateError('disk full')
    monkeypatch.setattr(state, 'record_delivery', fail_history)
    assert pipeline.run(CONFIG, 'public', path=path) == 1
    assert pipeline.run(CONFIG, 'public', path=path) == 0
    assert len(public) == 2


def test_corrupt_history_refuses_delivery(setup):
    import pytest
    path, public, *_ = setup
    state.history_path(path).write_text('{broken')
    with pytest.raises(state.StateError):
        pipeline.run(CONFIG, 'public', path=path)
    assert not public
