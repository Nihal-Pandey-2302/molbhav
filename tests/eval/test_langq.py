from molbhav.eval import langq


def test_blind_items_hide_configs_and_merge_identical_texts():
    msgs = [
        {
            "config": "a",
            "scenario": "s1",
            "out_id": "o1",
            "lang": "hi",
            "purpose": "ask",
            "text": "नमस्ते",
            "context": "",
        },
        {
            "config": "b",
            "scenario": "s1",
            "out_id": "o2",
            "lang": "hi",
            "purpose": "ask",
            "text": "नमस्ते",
            "context": "",
        },
        {
            "config": "b",
            "scenario": "s1",
            "out_id": "o3",
            "lang": "en",
            "purpose": "ask",
            "text": "Hello",
            "context": "",
        },
    ]
    blind, key = langq.blind_items(msgs)
    assert len(blind) == 2
    assert all(set(b) == {"id", "lang", "purpose", "text", "context"} for b in blind)
    assert sorted(len(v) for v in key.values()) == [1, 2]


def test_parse_scores():
    assert (
        langq.parse('x {"fluency":5,"language":4,"register":5,"clear":5,"natural":3}')["natural"]
        == 3
    )

    assert langq.parse("no json") is None
