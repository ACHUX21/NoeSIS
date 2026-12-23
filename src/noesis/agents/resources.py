"""Curated cybersecurity resources for the Archivist agent.

The catalog is intentionally small and hand-picked; the Archivist only cites
what this module returns, so it never invents links.
"""

import re

from pydantic import BaseModel


class Resource(BaseModel):
    slug: str
    title: str
    url: str
    description: str
    tags: list[str]

    @property
    def searchable(self) -> str:
        return " ".join([self.title, self.description, *self.tags, self.slug]).lower()


RESOURCES: tuple[Resource, ...] = (
    Resource(
        slug="portswigger-academy",
        title="PortSwigger Web Security Academy",
        url="https://portswigger.net/web-security",
        description="Free reading and hands-on labs for SQL injection, XSS, SSRF, authentication and more.",
        tags=["web", "sqli", "sql-injection", "xss", "csrf", "ssrf", "labs", "beginner"],
    ),
    Resource(
        slug="owasp-wstg",
        title="OWASP Web Security Testing Guide",
        url="https://owasp.org/www-project-web-security-testing-guide/",
        description="Methodology and checklists for testing web applications systematically.",
        tags=["web", "methodology", "testing", "checklist", "reference"],
    ),
    Resource(
        slug="hacktricks",
        title="HackTricks",
        url="https://book.hacktricks.wiki/",
        description="Practical techniques for web, Linux, Windows, and privilege escalation.",
        tags=["web", "linux", "windows", "privesc", "methodology", "reference"],
    ),
    Resource(
        slug="payloads-all-the-things",
        title="PayloadsAllTheThings",
        url="https://github.com/swisskyrepo/PayloadsAllTheThings",
        description="A catalogue of payloads and bypass techniques for web and command injection.",
        tags=["web", "payloads", "injection", "bypass", "reference"],
    ),
    Resource(
        slug="ctftime",
        title="CTFtime",
        url="https://ctftime.org/",
        description="Upcoming CTFs, writeups, and team rankings.",
        tags=["ctf", "events", "writeups", "community"],
    ),
    Resource(
        slug="picoctf",
        title="picoCTF",
        url="https://picoctf.org/",
        description="Beginner-friendly CTF challenges with a gentle learning curve.",
        tags=["ctf", "beginner", "practice", "labs"],
    ),
    Resource(
        slug="overthewire",
        title="OverTheWire Wargames",
        url="https://overthewire.org/wargames/",
        description="SSH-based wargames that teach Linux and security fundamentals.",
        tags=["linux", "beginner", "wargames", "practice", "ssh"],
    ),
    Resource(
        slug="tryhackme",
        title="TryHackMe",
        url="https://tryhackme.com/",
        description="Guided rooms across web, networking, forensics, and blue-team skills.",
        tags=["beginner", "guided", "labs", "blue", "forensics"],
    ),
    Resource(
        slug="hackthebox",
        title="Hack The Box",
        url="https://www.hackthebox.com/",
        description="Machines and challenges for practicing exploitation end to end.",
        tags=["practice", "labs", "machines", "pwn", "web"],
    ),
    Resource(
        slug="cryptohack",
        title="CryptoHack",
        url="https://cryptohack.org/",
        description="Interactive cryptography challenges from XOR basics to RSA and elliptic curves.",
        tags=["crypto", "cryptography", "rsa", "challenges", "beginner"],
    ),
    Resource(
        slug="crypto101",
        title="Crypto 101",
        url="https://www.crypto101.io/",
        description="A free introductory book on applied cryptography.",
        tags=["crypto", "cryptography", "book", "theory"],
    ),
    Resource(
        slug="dcode",
        title="dCode Cipher Tools",
        url="https://www.dcode.fr/en",
        description="Cipher identifiers and decoders for classical crypto challenges.",
        tags=["crypto", "ciphers", "classical", "tools", "encoding"],
    ),
    Resource(
        slug="pwn-college",
        title="pwn.college",
        url="https://pwn.college/",
        description="Structured, hands-on binary exploitation curriculum from ASU.",
        tags=["pwn", "binary", "exploitation", "course", "beginner"],
    ),
    Resource(
        slug="ropemporium",
        title="ROP Emporium",
        url="https://ropemporium.com/",
        description="Progressive return-oriented programming challenges with explanations.",
        tags=["pwn", "rop", "binary", "practice", "exploitation"],
    ),
    Resource(
        slug="how2heap",
        title="how2heap",
        url="https://github.com/shellphish/how2heap",
        description="Heap exploitation techniques demonstrated with runnable examples.",
        tags=["pwn", "heap", "glibc", "exploitation", "reference"],
    ),
    Resource(
        slug="ghidra",
        title="Ghidra",
        url="https://ghidra-sre.org/",
        description="Open-source reverse-engineering suite with a decompiler.",
        tags=["rev", "reverse-engineering", "decompiler", "tools"],
    ),
    Resource(
        slug="crackmes-one",
        title="crackmes.one",
        url="https://crackmes.one/",
        description="Community reverse-engineering challenges sorted by difficulty.",
        tags=["rev", "reverse-engineering", "practice", "challenges", "binary"],
    ),
    Resource(
        slug="gtfobins",
        title="GTFOBins",
        url="https://gtfobins.github.io/",
        description="Unix binaries that can be abused to bypass restrictions or escalate privileges.",
        tags=["linux", "privesc", "reference", "shell"],
    ),
    Resource(
        slug="lolbas",
        title="LOLBAS",
        url="https://lolbas-project.github.io/",
        description="Living-off-the-land binaries for Windows privilege escalation and execution.",
        tags=["windows", "privesc", "reference", "blue"],
    ),
    Resource(
        slug="mitre-attack",
        title="MITRE ATT&CK",
        url="https://attack.mitre.org/",
        description="Adversary tactics and techniques used for detection engineering and blue-team work.",
        tags=["blue", "detection", "threat", "reference", "forensics"],
    ),
    Resource(
        slug="wireshark-sample-captures",
        title="Wireshark Sample Captures",
        url="https://wiki.wireshark.org/SampleCaptures",
        description="Public packet captures for practicing traffic analysis.",
        tags=["forensics", "pcap", "network", "practice", "tools"],
    ),
    Resource(
        slug="cyberdefenders",
        title="CyberDefenders",
        url="https://cyberdefenders.org/",
        description="Blue-team and forensics challenges based on real incidents.",
        tags=["forensics", "blue", "practice", "challenges", "pcap"],
    ),
    Resource(
        slug="blueteamlabs",
        title="Blue Team Labs Online",
        url="https://blueteamlabs.online/",
        description="Defensive security labs covering logs, memory, and incident response.",
        tags=["blue", "forensics", "labs", "incident-response", "practice"],
    ),
    Resource(
        slug="osint-framework",
        title="OSINT Framework",
        url="https://osintframework.com/",
        description="A categorized map of open-source intelligence tools and sources.",
        tags=["osint", "recon", "tools", "reference"],
    ),
    Resource(
        slug="bellingcat-toolkit",
        title="Bellingcat Online Investigation Toolkit",
        url="https://bellingcat.gitbook.io/toolkit",
        description="Practical OSINT techniques and tooling for investigations.",
        tags=["osint", "recon", "investigation", "methodology"],
    ),
    Resource(
        slug="cyberchef",
        title="CyberChef",
        url="https://gchq.github.io/CyberChef/",
        description="Browser-based encoding, decoding, and data-manipulation workbench.",
        tags=["tools", "encoding", "crypto", "forensics", "misc"],
    ),
)

SYNONYMS: dict[str, tuple[str, ...]] = {
    "sqli": ("sql", "injection"),
    "xss": ("cross-site", "scripting"),
    "csrf": ("cross-site", "request", "forgery"),
    "ssrf": ("server-side", "request", "forgery"),
    "pwn": ("binary", "exploitation", "exploit"),
    "rev": ("reverse", "reversing", "decompiler"),
    "osint": ("recon", "investigation"),
    "privesc": ("privilege", "escalation"),
    "forensics": ("pcap", "disk", "memory", "blue"),
    "crypto": ("cryptography", "cipher", "rsa"),
    "web": ("http", "browser", "webapp"),
    "networking": ("network", "pcap", "traffic"),
    "blue": ("defense", "detection", "incident"),
}

STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "best", "but", "by", "can", "do",
        "does", "for", "from", "get", "good", "help", "how", "i", "in", "is", "it",
        "learn", "learning", "like", "looking", "me", "my", "of", "on", "or", "please",
        "practice", "resource", "resources", "should", "some", "that", "the", "this",
        "to", "want", "what", "where", "with", "you",
    }
)


def tokens(query: str) -> list[str]:
    found: list[str] = []
    for raw in re.split(r"[^a-z0-9]+", query.lower()):
        if len(raw) < 2 or raw in STOPWORDS:
            continue
        if len(raw) > 4 and raw.endswith("s"):
            raw = raw[:-1]
        found.append(raw)
    return found


def find_resources(query: str, limit: int = 4) -> list[Resource]:
    """Rank catalog entries against the query; best matches first."""
    words = tokens(query)
    if not words:
        return []

    scored: list[tuple[int, Resource]] = []
    for resource in RESOURCES:
        haystack = resource.searchable
        tags = [tag.lower() for tag in resource.tags]
        score = 0
        for word in words:
            variants = (word, *SYNONYMS.get(word, ()))
            if any(variant in tag for variant in variants for tag in tags):
                score += 3
            elif any(variant in haystack for variant in variants):
                score += 1
        if score:
            scored.append((score, resource))

    scored.sort(key=lambda item: -item[0])  # stable: ties keep curated order
    return [resource for _, resource in scored[:limit]]
