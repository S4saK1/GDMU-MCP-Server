"""Student -> Audit -> Response."""

from _bootstrap import build_facade, load_student


def main():
    profile, major = load_student("alice")
    facade = build_facade(major)
    response = facade.get_student_status(profile)
    print(f"Student: {profile.student_id_hash[:12]} ({major})")
    print(f"Type   : {response.type}")
    print(f"Summary: {response.summary}")
    for fact in response.facts:
        print(f"  fact: {fact}")
    for evidence in response.evidence:
        print(f"  evidence: {evidence}")
    print(f"Hash   : {response.response_hash}")


if __name__ == "__main__":
    main()
