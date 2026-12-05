"""Reject unrelated prompts before generation or persistence can start."""

import os
import sys
import unittest
from unittest.mock import Mock, patch

from bson import ObjectId
from flask import Flask


BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from routes.chat import chat_bp
from utils import gemini
from utils.gemini import GeminiTemporaryUnavailableError
from utils.gemini_prompt import validate_architectural_prompt


UNRELATED_PROMPTS = (
    "hi",
    "HI!",
    "hello",
    "Hey, what's up?",
    "how are you",
    "How are you today?",
    "good morning",
    "thanks for helping",
    "Please help me",
    "What is the weather today?",
    "Please write a poem about friendship",
    "Write a poem about a kitchen",
    "Tell me a joke about a house",
    "Write a Python script to add two numbers",
    "Write a Python script to draw a house",
    "Design a logo for my business",
    "Explain software architecture",
    "Explain network architecture",
    "Play house music",
    "Create a chat room",
    "Install Windows updates",
    "Help with Microsoft Office",
    "What is modern art?",
    "How are you in this modern world?",
    "I like modern music",
    "Explain coastal weather",
    "How do I cook pasta?",
    "My roommate is funny",
    "Create a homepage for my website",
    "Explain bedrock geology",
    "asdfghjkl",
)


class ArchitecturalPromptValidationTests(unittest.TestCase):
    def test_empty_and_non_string_values_are_rejected(self):
        for prompt in (None, "", "   ", 42, True, [], {"house": "modern"}):
            with self.subTest(prompt=prompt):
                valid, error = validate_architectural_prompt(prompt)
                self.assertFalse(valid)
                self.assertIsInstance(error, str)
                self.assertTrue(error.strip())

    def test_conversation_and_unrelated_content_are_rejected(self):
        for prompt in UNRELATED_PROMPTS:
            with self.subTest(prompt=prompt):
                valid, error = validate_architectural_prompt(prompt)
                self.assertFalse(valid)
                self.assertTrue(error)

    def test_architectural_requests_are_accepted(self):
        for prompt in (
            "Design a 3 bedroom house with a kitchen and living room",
            "Hi, design a modern two-storey home",
            "Hello! I need a 2 bedroom apartment layout",
            "Create a floor plan for a 25 x 40 ft plot",
            "Add a bathroom beside the bedroom",
            "Move the kitchen door to the left",
            "Design an open-plan office with a meeting room",
            "Add a balcony to the first floor",
            "Design a loft",
            "Design a penthouse",
            "fix main gate",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual((True, None), validate_architectural_prompt(prompt))

    def test_contextual_refinements_require_an_existing_design(self):
        for prompt in (
            "Make it bigger",
            "Switch to modern",
            "use a coastal aesthetic",
            "make the materials warmer and more luxurious",
            "use black aluminium frames",
            "the colors look too generic",
            "that is not unique style",
            "make it warmer and more luxurious",
        ):
            with self.subTest(prompt=prompt):
                self.assertFalse(validate_architectural_prompt(prompt)[0])
                self.assertEqual(
                    (True, None),
                    validate_architectural_prompt(prompt, allow_refinement=True),
                )

    def test_existing_design_context_does_not_allow_unrelated_chat(self):
        for prompt in (*UNRELATED_PROMPTS, "Make a sandwich"):
            with self.subTest(prompt=prompt):
                self.assertFalse(
                    validate_architectural_prompt(prompt, allow_refinement=True)[0]
                )


class OllamaGenerationTests(unittest.TestCase):
    def test_ollama_uses_local_endpoint_and_passes_parsed_intent_to_solver(self):
        response = Mock(ok=True, is_redirect=False)
        response.json.return_value = {"choices": [{"message": {"content": '{"rooms": []}'}}]}
        design = {"house": {"floors": 1}}
        prompt = "Design a one-bedroom house with a kitchen."
        with (
            patch.object(gemini.requests, "post", return_value=response) as post,
            patch.object(gemini, "_normalize_design", return_value=design) as normalize,
            patch.object(gemini, "_validate_home_design_schema", return_value=(True, [])),
        ):
            self.assertEqual(design, gemini.generate_home_design(prompt, layout_constraints={}, provider="ollama"))
        self.assertEqual(("http://127.0.0.1:11434/v1/chat/completions",), post.call_args.args)
        request = post.call_args.kwargs
        self.assertNotIn("Authorization", request["headers"])
        self.assertEqual("qwen2.5:3b", request["json"]["model"])
        self.assertEqual({"role": "user", "content": prompt}, request["json"]["messages"][-1])
        self.assertEqual({"rooms": []}, normalize.call_args.args[0])


class PromptValidationRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config["TESTING"] = True
        self.app.register_blueprint(chat_bp, url_prefix="/api")
        self.client = self.app.test_client()
        self.user_id = ObjectId()
        self.project_id = ObjectId()
        self.project = {
            "_id": self.project_id,
            "user_id": self.user_id,
            "style": "modern",
            "version_count": 0,
        }
        self.projects = Mock()
        self.projects.find_one.return_value = self.project
        self.versions = Mock()
        self.versions.find_one.return_value = None
        self.designs = Mock()
        self.generation = Mock(
            side_effect=GeminiTemporaryUnavailableError("generation reached")
        )
        self.blender = Mock()
        self.build_3d = Mock()
        self.refinement = Mock()
        self.layout_refinement = Mock()
        patches = (
            patch("utils.middleware.decode_token", return_value={
                "sub": str(self.user_id), "email": "owner@example.com",
            }),
            patch("routes.chat.projects_collection", return_value=self.projects),
            patch("routes.chat.versions_collection", return_value=self.versions),
            patch("routes.chat.designs_collection", return_value=self.designs),
            patch("routes.chat.generate_home_design", self.generation),
            patch("routes.chat.generate_3d_house_model", self.blender),
            patch("routes.chat._start_3d_generation", self.build_3d),
            patch("routes.chat.apply_targeted_refinement", self.refinement),
            patch("routes.chat.apply_layout_refinement", self.layout_refinement),
        )
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.headers = {"Authorization": "Bearer test-token"}
        self.endpoints = (
            "/api/chat",
            f"/api/projects/{self.project_id}/generate",
        )

    def assert_no_generation_or_writes(self):
        self.generation.assert_not_called()
        self.blender.assert_not_called()
        self.build_3d.assert_not_called()
        self.refinement.assert_not_called()
        self.layout_refinement.assert_not_called()
        for collection in (self.projects, self.versions, self.designs):
            collection.insert_one.assert_not_called()
            collection.update_one.assert_not_called()
            collection.find_one_and_update.assert_not_called()

    def test_both_generation_routes_reject_non_architectural_inputs(self):
        for endpoint in self.endpoints:
            for prompt in UNRELATED_PROMPTS:
                with self.subTest(endpoint=endpoint, prompt=prompt):
                    response = self.client.post(
                        endpoint, json={"prompt": prompt}, headers=self.headers,
                    )
                    self.assertEqual(400, response.status_code, response.get_json())
                    self.assertTrue(response.get_json().get("error"))
                    self.assert_no_generation_or_writes()

    def test_both_generation_routes_forward_the_selected_provider(self):
        for endpoint in self.endpoints:
            for provider in ("deepseek", "ollama"):
                with self.subTest(endpoint=endpoint, provider=provider):
                    response = self.client.post(endpoint, json={
                        "prompt": "Design a one-bedroom house with a kitchen.",
                        "provider": provider,
                    }, headers=self.headers)
                    self.assertEqual(503, response.status_code, response.get_json())
                    self.assertEqual(provider, self.generation.call_args.kwargs["provider"])

    def test_repeating_the_original_integrated_home_brief_runs_fresh_generation(self):
        prompt = (
            "Design a two-story home on a 30 ft wide x 40 ft deep plot. "
            "Integrate the staircase into an existing living, dining, or circulation area. "
            "Do not create a separate stair room."
        )
        self.versions.find_one.return_value = {
            "_id": ObjectId(), "project_id": self.project_id, "user_id": self.user_id,
            "prompt": prompt, "design": {"rooms": [{"type": "living_room"}, {"type": "dining_room"}]},
        }
        response = self.client.post(self.endpoints[1], json={"prompt": prompt}, headers=self.headers)
        self.assertEqual(503, response.status_code, response.get_json())
        self.refinement.assert_not_called()
        self.generation.assert_called_once()
        self.assertEqual(prompt, self.generation.call_args.kwargs["constraints_prompt"])
        self.assertIsNone(self.generation.call_args.kwargs["layout_constraints"])

    def test_both_generation_routes_handle_empty_or_non_string_prompt(self):
        for endpoint in self.endpoints:
            for payload in (
                {}, {"prompt": ""}, {"prompt": "   "}, {"prompt": None},
                {"prompt": 42}, {"prompt": True}, {"prompt": []},
                {"prompt": {"house": "modern"}},
            ):
                with self.subTest(endpoint=endpoint, payload=payload):
                    response = self.client.post(
                        endpoint, json=payload, headers=self.headers,
                    )
                    self.assertEqual(400, response.status_code, response.get_json())
                    self.assertTrue(response.get_json().get("error"))
                    self.assert_no_generation_or_writes()

    def test_existing_design_does_not_turn_greetings_into_refinements(self):
        self.versions.find_one.return_value = {
            "_id": ObjectId(), "project_id": self.project_id,
            "user_id": self.user_id, "design": {"rooms": []},
        }
        for prompt in ("hi", "how are you", "Write a Python script"):
            with self.subTest(prompt=prompt):
                response = self.client.post(
                    self.endpoints[1], json={"prompt": prompt}, headers=self.headers,
                )
                self.assertEqual(400, response.status_code, response.get_json())
                self.assert_no_generation_or_writes()

    def test_both_generation_routes_reject_non_object_json(self):
        for endpoint in self.endpoints:
            for payload in (None, [], ["hi"], "hello", 42, True):
                with self.subTest(endpoint=endpoint, payload=payload):
                    response = self.client.post(
                        endpoint, json=payload, headers=self.headers,
                    )
                    self.assertEqual(400, response.status_code, response.get_json())
                    self.assertTrue(response.get_json().get("error"))
                    self.assert_no_generation_or_writes()

    def test_layout_refine_route_rejects_chat_before_applying_edits(self):
        version_id = ObjectId()
        self.versions.find_one.return_value = {
            "_id": version_id, "project_id": self.project_id,
            "user_id": self.user_id, "design": {"floors": []},
        }
        endpoint = (
            f"/api/projects/{self.project_id}/versions/{version_id}/layout/refine"
        )
        for prompt in (
            "hi", "how are you", "What is modern art?",
            "How are you in this modern world?", "I like modern music",
            "Explain coastal weather",
        ):
            with self.subTest(prompt=prompt):
                response = self.client.post(
                    endpoint, json={"prompt": prompt}, headers=self.headers,
                )
                self.assertEqual(400, response.status_code, response.get_json())
                self.assertTrue(response.get_json().get("error"))
                self.assert_no_generation_or_writes()

    def test_contextual_edit_needs_a_design_and_reaches_refinement_only(self):
        prompt = "Make it bigger"
        for endpoint in self.endpoints:
            with self.subTest(endpoint=endpoint, existing_design=False):
                response = self.client.post(
                    endpoint, json={"prompt": prompt}, headers=self.headers,
                )
                self.assertEqual(400, response.status_code, response.get_json())
                self.assert_no_generation_or_writes()

        base_design = {"rooms": [{"id": "bedroom", "type": "bedroom"}]}
        self.versions.find_one.return_value = {
            "_id": ObjectId(), "project_id": self.project_id,
            "user_id": self.user_id, "design": base_design,
        }
        self.refinement.return_value = (None, {"handled": False, "errors": []})
        response = self.client.post(
            self.endpoints[1], json={"prompt": prompt}, headers=self.headers,
        )
        self.assertEqual(422, response.status_code, response.get_json())
        self.refinement.assert_called_once_with(
            base_design, prompt, requested_style="modern"
        )
        self.generation.assert_not_called()
        self.versions.insert_one.assert_not_called()
        self.projects.update_one.assert_not_called()

    def test_valid_architectural_prompt_still_reaches_generation(self):
        prompt = "Hi, design a modern house with 3 bedrooms and a kitchen"
        for endpoint in self.endpoints:
            with self.subTest(endpoint=endpoint):
                self.generation.reset_mock()
                response = self.client.post(
                    endpoint, json={"prompt": prompt}, headers=self.headers,
                )
                self.assertEqual(503, response.status_code, response.get_json())
                self.generation.assert_called_once()
                self.assertEqual(
                    prompt, self.generation.call_args.kwargs["constraints_prompt"]
                )


if __name__ == "__main__":
    unittest.main()
