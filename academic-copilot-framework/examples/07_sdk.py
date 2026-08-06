"""Full SDK session flow: create -> answer -> what-if."""

from _bootstrap import build_facade, load_student
from simulation.models import SimulationScenario
from simulation.scenario import operation_from_dict


def main():
    profile, major = load_student("charlie")
    facade = build_facade(major)

    session = facade.create_session(profile)
    print("session:", session.to_dict())

    answer = facade.answer_session(session, profile, "我能不能按时毕业？")
    print("answer summary:", answer.summary)

    scenario = SimulationScenario(
        description="retake_internship",
        operations=(
            operation_from_dict(
                {"type": "ADD_COURSE", "course": "毕业实习", "credits": 40.0}
            ),
        ),
    )
    sim = facade.simulate(profile, scenario)
    print("simulation:", sim.to_dict())


if __name__ == "__main__":
    main()
