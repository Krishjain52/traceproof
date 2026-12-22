from traceproof.demo import main


def test_demo_accepts_true_claims_and_rejects_false_ones(capsys):
    main()
    out = capsys.readouterr().out
    assert out.count("supported") == 3 and out.count("contradicted") == 2
    assert "Removed:   Account 070_HUB received 63,600 in total." in out
