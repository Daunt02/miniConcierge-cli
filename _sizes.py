import os
dirs = ['src/mini_concierge/cli/core', 'src/mini_concierge/cli/commands',
        'miniHDC', 'miniSLM', 'src/mini_concierge/mini_concierge/core',
        'src/mini_concierge/mini_concierge/services', 'src/mini_concierge/sentinel']
for d in dirs:
    if not os.path.isdir(d):
        continue
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f)
        if os.path.isfile(p) and (f.endswith('.py') or f.endswith('.md')):
            try:
                n = sum(1 for _ in open(p, encoding='utf-8', errors='ignore'))
            except Exception:
                n = -1
            print(f'{n:6d}  {p}')