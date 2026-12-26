"""Small engineering trial. No reading of submissions, model files or previous tests."""

import re

from .cards import TASKS, prompt

MODELS = ("qwen", "yi")


def plan():
    jobs = []
    for index, model in enumerate(MODELS):
        for rep in range(3):
            for j, task in enumerate(TASKS):
                jobs.append(
                    dict(
                        job_id=f"demo-{model}-{task}-{rep + 1}",
                        model=model,
                        task=task,
                        prompt=prompt(task),
                        seed=8071001 + 100 * index + 3 * rep + j,
                        temperature=0.6,
                        top_p=0.95,
                        max_new_tokens=768,
                        top_k=0,
                        repetition_penalty=1.0,
                    )
                )
    return jobs


def extract(raw):
    """Use one unambiguous Python block or retain the whole response. No code repair."""
    if raw.count("\x60\x60\x60") == 2:
        m = re.search(
            r"^[ \t]*\x60{3}(?:python(?:3(?:\.11)?)?|py)?[ \t]*\r?\n(.*?)\r?\n[ \t]*\x60{3}[ \t]*\r?$",
            raw,
            re.M | re.S | re.I,
        )
        if m:
            return m[1], "block"
    return raw, "raw"
