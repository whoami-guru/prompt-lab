"""python -m aikit           checks the model set up in .env with one tiny request (the key is never printed)
python -m aikit --embed   also checks the embedding model (Task 2 onwards)
"""
import sys

from . import LLMError, Model


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if (sys.stdout.encoding or '').lower().replace('-', '') != 'utf8':
        sys.stdout.reconfigure(errors='replace')
    try:
        model = Model()
        print('Model:', model.describe())
        reply = model.ask('Reply with the single word: ready')
        print(f'Reply: {reply.text.strip()[:120]!r} ({reply.seconds:.1f} s, {reply.output_tokens} output tokens)')
        if model.provider == 'offline':
            print('This is the offline stand-in, not an AI: fine for checking code. Set LLM_PROVIDER for real answers.')
        if '--embed' in argv:
            import os
            provider = os.environ.get('EMBED_PROVIDER', '').strip().lower() or model.provider
            if provider in ('tfidf', 'offline', 'groq', 'sentence-transformers'):
                print(f'EMBED_PROVIDER={provider}: no remote embedding model to check here.')
            else:
                embedder = model if provider == model.provider else Model(provider=provider)
                vectors = embedder.embed(['The library opens at 8 am.'], kind='document')
                print(f'Embeddings: {embedder.provider}, {len(vectors[0])} numbers per text')
        return 0
    except LLMError as err:
        print(f'Problem ({err.kind}): {err}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
