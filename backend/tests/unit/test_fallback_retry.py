from tabscribe.jobs import arrange_io, stages
from tabscribe.project.store import ProjectStore, SourceSpec


def test_a_failed_helper_is_tried_again_and_later_stages_follow(tmp_path, monkeypatch):
    ran, fail = [], [True]

    def bass(ctx, _deps):
        ran.append("bass")
        if fail[0]:
            ctx.fell_back.add("bass")
        return {}

    def ir(_ctx, _deps):
        ran.append("ir")
        return {}

    monkeypatch.setattr(stages, "STAGES", [stages.Stage("bass", "Bass", 1, [], bass),
                                           stages.Stage("ir", "IR", 1, ["bass"], ir)])
    monkeypatch.setattr(stages, "BY_NAME", {}, raising=False)
    monkeypatch.setattr(stages, "_all_deps", lambda st: set(st.deps))
    monkeypatch.setattr(arrange_io, "rebuild", lambda _p: None)
    p = ProjectStore(tmp_path).create(SourceSpec(kind="file", path="x.wav"), "song")

    def run():
        ran.clear()
        stages.run_pipeline(p, lambda _e: None)
        return list(ran)

    assert run() == ["bass", "ir"]
    fail[0] = False
    assert run() == ["bass", "ir"]  # tried again
    assert run() == []  # worked: saved now
