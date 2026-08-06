"""Recovery plan generation."""

from _bootstrap import build_facade, load_student


def main():
    profile, major = load_student("charlie")
    facade = build_facade(major)
    result = facade.generate_plan(
        profile, goal={"target_status": "PASS", "deadline": "2027"}
    )
    print(f"Plan for {profile.student_id_hash[:12]}")
    print(f"Outcome: {result.outcome}")
    for plan in result.plans:
        print("  plan:", plan.to_dict())
    print(f"Hash   : {result.plan_hash}")


if __name__ == "__main__":
    main()
