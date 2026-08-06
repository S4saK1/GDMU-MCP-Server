"""What-if simulation: add a course -> re-decide -> replay diff."""

from _bootstrap import build_facade, load_student
from simulation.models import SimulationScenario
from simulation.scenario import operation_from_dict


def main():
    profile, major = load_student("charlie")
    facade = build_facade(major)
    scenario = SimulationScenario(
        description="add_internship",
        operations=(
            operation_from_dict(
                {"type": "ADD_COURSE", "course": "毕业实习", "credits": 40.0}
            ),
        ),
    )
    result = facade.simulate(profile, scenario)
    print(f"What-if for {profile.student_id_hash[:12]}: {scenario.description}")
    print(result.to_dict())


if __name__ == "__main__":
    main()
