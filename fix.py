content = open('main.py').read()

fixed = content.replace(
    'def new_board() -> list:\nreturn',
    'def new_board() -> list:\n    return'
).replace(
    'def check_winner(board: list):\n    wins',
    'def check_winner(board: list):\n    wins'
)

# Fix all functions indentation
import re
lines = content.split('\n')
result = []
inside_func = False
for line in lines:
    if line.startswith('def '):
        inside_func = True
        result.append(line)
    elif inside_func and line and not line.startswith(' ') and not line.startswith('def ') and not line.startswith('import') and not line.startswith('from') and not line.startswith('#'):
        result.append('    ' + line)
    else:
        result.append(line)

open('main.py','w').write('\n'.join(result))
print("Done")
