"""One question to Claude through Anthropic's own SDK, in its own Python (.venv-ai). The key arrives on standard input and is written nowhere."""
import json
import sys

import anthropic

MODEL = 'claude-opus-5-6'


def main():
    ask = json.loads(sys.stdin.read())
    client = anthropic.Anthropic(api_key=ask['key'], timeout=75.0, max_retries=1, **({'base_url': ask['base']} if ask.get('base') else {}))
    try:
        if ask['do'] == 'check':
            client.models.retrieve(MODEL)       # costs nothing: does this key open this model?
            return dict(ok=True)
        r = client.beta.messages.create(
            model=MODEL, max_tokens=8000, system=ask['system'], messages=ask['messages'],
            output_config={'effort': 'medium', 'format': {'type': 'json_schema', 'schema': ask['schema']}},
            betas=['server-side-fallback-2026-07-01'], fallbacks='default')
        used = dict(input=r.usage.input_tokens, output=r.usage.output_tokens, model=r.model)
        if r.stop_reason != 'end_turn':
            return dict(ok=False, why='refusal' if r.stop_reason == 'refusal' else 'unfinished', used=used)
        text = next(b.text for b in reversed(r.content) if b.type == 'text')
        return dict(ok=True, answer=json.loads(text), used=used)
    except anthropic.AuthenticationError:
        return dict(ok=False, why='key')
    except (anthropic.PermissionDeniedError, anthropic.NotFoundError):
        return dict(ok=False, why='model')
    except anthropic.RateLimitError:
        return dict(ok=False, why='busy')
    except anthropic.BadRequestError as exc:
        return dict(ok=False, why='credit' if 'credit' in str(exc.message).lower() else 'request')
    except anthropic.APIStatusError as exc:
        return dict(ok=False, why='credit' if exc.status_code == 402 else 'server')
    except anthropic.APIConnectionError:
        return dict(ok=False, why='network')
    except (StopIteration, ValueError):
        return dict(ok=False, why='unfinished')


if __name__ == '__main__':
    sys.stdout.write('\n@@'+json.dumps(main(), ensure_ascii=False))
