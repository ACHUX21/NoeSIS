from noesis.agents.resources import find_resources


def test_web_sqli_ranks_portswigger_first():
    results = find_resources("web sqli")
    assert results
    assert results[0].slug == "portswigger-academy"
    assert any(resource.slug == "payloads-all-the-things" for resource in results)


def test_forensics_pcap_finds_practice_material():
    slugs = {resource.slug for resource in find_resources("forensics pcap")}
    assert "wireshark-sample-captures" in slugs
    assert "cyberdefenders" in slugs


def test_reverse_engineering_finds_ghidra():
    slugs = {resource.slug for resource in find_resources("reverse engineering binary")}
    assert "ghidra" in slugs


def test_empty_and_unrelated_queries_return_nothing():
    assert find_resources("") == []
    assert find_resources("   ") == []
    assert find_resources("zzzz qqqq") == []


def test_result_limit():
    assert len(find_resources("web linux forensics crypto", limit=2)) == 2
