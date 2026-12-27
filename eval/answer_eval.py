"""Answer eval entry point. Same as `uv run gatekube eval-answers ...`.

uv run python eval/answer_eval.py --split dev --limit 20
"""

from gatekube.cli import app

if __name__ == "__main__":
    app(["eval-answers", *__import__("sys").argv[1:]])
