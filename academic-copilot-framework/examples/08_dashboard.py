"""Text dashboard over the demo students."""

from _bootstrap import build_facade, load_student


def main():
    students = ["alice", "bob", "charlie"]
    print(f"{'Student':<14} {'Major':<10} {'Status':<10} {'Summary'}")
    print("-" * 78)
    seen = {}
    for name in students:
        profile, major = load_student(name)
        if major not in seen:
            seen[major] = build_facade(major)
        facade = seen[major]
        response = facade.get_student_status(profile)
        summary = (response.summary or "")[:48]
        status = response.decision.get("status", response.type)
        print(f"{name:<14} {major:<10} {status:<10} {summary}")


if __name__ == "__main__":
    main()
