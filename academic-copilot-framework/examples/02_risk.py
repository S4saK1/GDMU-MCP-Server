"""Graduation risk explanation."""

from _bootstrap import build_facade, load_student


def main():
    profile, major = load_student("bob")
    facade = build_facade(major)
    response = facade.explain_risk(profile)
    print(f"Risk for {profile.student_id_hash[:12]}")
    print(f"Summary: {response.summary}")
    for evidence in response.evidence:
        print(f"  - {evidence}")


if __name__ == "__main__":
    main()
