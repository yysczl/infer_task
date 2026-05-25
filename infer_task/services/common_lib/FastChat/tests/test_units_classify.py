import dataclasses
import logging

import pytest
import config
import requests

from fastchat.serve.openai.protocol import ClassificationResponse

# pytest tests/test_units_classify.py

# Configure logger
logger = logging.getLogger(__name__)

@pytest.mark.asyncio
def test_classify_text_1_str_text_2_list():
    text_1 = "The capital of Brazil is Brasilia."
    text_2 = "The capital of France is Paris."

    classify_response = requests.post(
        url = f"{config.build_server_url()}/classify",
        json={
            "model": config.MODEL_NAME,
            "input": [text_1, text_2]
        },
    )
    logger.info(f"score_response: {classify_response.json()}")
    classify_response.raise_for_status()
    probabilities = ClassificationResponse.model_validate(classify_response.json())

    assert probabilities.id is not None
    assert probabilities.data is not None
    assert len(probabilities.data) == 2
    assert probabilities.data[0].label == "Spoiled"
    assert probabilities.data[1].label == "Spoiled"

@pytest.mark.asyncio
def test_classify_max_model_len():
    text_1 = "The capital of Brazil is Brasilia." * 1000
    text_2 = "The capital of France is Paris."


    classify_response = requests.post(
        url = f"{config.build_server_url()}/classify",
        json={
            "model": config.MODEL_NAME,
            "input": [text_1, text_2,],
        },
    )

    assert classify_response.status_code == 400
    # Assert just a small fragments of the response
    assert "Please reduce the length of the input." in classify_response.text

    # Test truncation
    classify_response = requests.post(
        url = f"{config.build_server_url()}/classify",
        json={
            "model": config.MODEL_NAME,
            "input": [text_1, text_2,],
            "truncate_prompt_tokens": 4097,
        },
    )
    logging.info(f"classify_response: {classify_response.status_code}, {classify_response.text}")

    assert classify_response.status_code == 400
    assert "Please, select a smaller truncation size." in classify_response.text
