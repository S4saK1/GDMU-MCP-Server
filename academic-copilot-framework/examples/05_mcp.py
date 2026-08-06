"""MCP-style request/response over the unified contracts."""

from _bootstrap import build_facade, load_student
from api.contracts import request_from_dict, response_from_copilot


def main():
    profile, major = load_student("alice")
    facade = build_facade(major)

    payload = {
        "student_hash": profile.student_id_hash,
        "query": "我差多少学分毕业？",
        "intent": "",
        "parameters": {},
    }
    request = request_from_dict(payload)
    session = facade.create_session(profile)
    copilot_response = facade.answer_session(session, profile, payload["query"])
    api_response = response_from_copilot(copilot_response)
    print("ApiRequest hash:", request.request_hash)
    print("ApiResponse hash:", api_response.hash)
    print(api_response.to_dict())


if __name__ == "__main__":
    main()
