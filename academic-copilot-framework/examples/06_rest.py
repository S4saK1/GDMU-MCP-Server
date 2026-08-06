"""REST-style flow using the unified API contracts (no server needed)."""

from _bootstrap import build_facade, load_student
from api.contracts import request_from_dict, response_to_dict
from copilot.intent import QueryIntent


def main():
    profile, major = load_student("bob")
    facade = build_facade(major)

    # POST /session
    session = facade.create_session(profile, created_from="rest")
    print("POST /session ->", session.to_dict())

    # POST /session/{id}/query
    payload = {
        "student_hash": profile.student_id_hash,
        "query": "我的毕业风险是什么？",
        "intent": "RISK_EXPLANATION",
        "parameters": {},
        "request_id": f"rest-{session.session_id[:8]}",
    }
    request = request_from_dict(payload)
    _ = request  # contract demonstrated above
    copilot_response = facade.answer_session(
        session, profile, payload["query"], intent=QueryIntent.RISK_EXPLANATION
    )
    response = response_to_dict(
        type("R", (), {"to_dict": lambda self: copilot_response.to_dict()})()
    )
    print("POST /session/{id}/query ->", response)


if __name__ == "__main__":
    main()
