import dataclasses
import logging

import pytest
import config
import requests

from fastchat.serve.openai.protocol import ScoreResponse

# pytest tests/test_units_classify.py

# Configure logger
logger = logging.getLogger(__name__)

@pytest.mark.asyncio
def test_text_1_str_text_2_list():
    text_1 = "What is the capital of France?"
    text_2 = ["The capital of Brazil is Brasilia.", "The capital of France is Paris."]

    score_response = requests.post(
        url = f"{config.build_server_url()}/score",
        json={
            "model": config.MODEL_NAME,
            "text_1": text_1,
            "text_2": text_2,
        },
    )
    logger.info(f"score_response: {score_response.json()}")
    score_response.raise_for_status()
    score = ScoreResponse.model_validate(score_response.json())

    assert score.id is not None
    assert score.data is not None
    assert len(score.data) == 2
    assert score.data[0].score <= 0.01
    assert score.data[1].score >= 0.9


@pytest.mark.asyncio
def test_text_1_list_text_2_list():
    text_1 = [
        "What is the capital of the United States?",
        "What is the capital of France?",
    ]
    text_2 = ["The capital of Brazil is Brasilia.", "The capital of France is Paris."]

    score_response = requests.post(
        url = f"{config.build_server_url()}/score",
        json={
            "model": config.MODEL_NAME,
            "text_1": text_1,
            "text_2": text_2,
        },
    )
    score_response.raise_for_status()
    score = ScoreResponse.model_validate(score_response.json())

    assert score.id is not None
    assert score.data is not None
    assert len(score.data) == 2
    assert score.data[0].score <= 0.01
    assert score.data[1].score >= 0.9


@pytest.mark.asyncio
def test_text_1_str_text_2_str():
    text_1 = "What is the capital of France?"
    text_2 = "The capital of France is Paris."

    score_response = requests.post(
        url = f"{config.build_server_url()}/score",
        json={
            "model": config.MODEL_NAME,
            "text_1": text_1,
            "text_2": text_2,
        },
    )
    score_response.raise_for_status()
    score = ScoreResponse.model_validate(score_response.json())

    assert score.id is not None
    assert score.data is not None
    assert len(score.data) == 1
    assert score.data[0].score >= 0.9


@pytest.mark.asyncio
def test_score_max_model_len():
    text_1 = "What is the capital of France?" * 1000
    text_2 = ["The capital of Brazil is Brasilia.", "The capital of France is Paris."]

    score_response = requests.post(
        url = f"{config.build_server_url()}/score",
        json={
            "model": config.MODEL_NAME,
            "text_1": text_1,
            "text_2": text_2,
        },
    )

    assert score_response.status_code == 400
    # Assert just a small fragments of the response
    assert "Please reduce the length of the input." in score_response.text

    # Test truncation
    score_response = requests.post(
        url = f"{config.build_server_url()}/score",
        json={
            "model": config.MODEL_NAME,
            "text_1": text_1,
            "text_2": text_2,
            "truncate_prompt_tokens": 4097,
        },
    )
    logging.info(f"score_response: {score_response.status_code}, {score_response.text}")

    assert score_response.status_code == 400
    assert "Please, select a smaller truncation size." in score_response.text
