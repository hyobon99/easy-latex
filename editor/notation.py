"""Inline math vocabulary shared by the visual editor and the manuscript parser."""
from i18n import tr, localized
import re

# Use primitive or standard LaTeX commands so the author need not add packages.
SYMBOLS = {
    'times': '×', 'cdot': '·', 'pm': '±', 'div': '÷', 'mp': '∓',
    'approx': '≈', 'leq': '≤', 'geq': '≥', 'neq': '≠', 'infty': '∞',
    'sum': '∑', 'int': '∫', 'prod': '∏', 'partial': '∂', 'nabla': '∇',
    'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'epsilon': 'ϵ',
    'varepsilon': 'ε', 'zeta': 'ζ', 'eta': 'η', 'theta': 'θ', 'vartheta': 'ϑ',
    'iota': 'ι', 'kappa': 'κ', 'lambda': 'λ', 'mu': 'μ', 'nu': 'ν',
    'xi': 'ξ', 'pi': 'π', 'varpi': 'ϖ', 'rho': 'ρ', 'varrho': 'ϱ',
    'sigma': 'σ', 'varsigma': 'ς', 'tau': 'τ', 'upsilon': 'υ', 'phi': 'ϕ',
    'varphi': 'φ', 'chi': 'χ', 'psi': 'ψ', 'omega': 'ω',
    'Gamma': 'Γ', 'Delta': 'Δ', 'Theta': 'Θ', 'Lambda': 'Λ', 'Xi': 'Ξ',
    'Pi': 'Π', 'Sigma': 'Σ', 'Upsilon': 'Υ', 'Phi': 'Φ', 'Psi': 'Ψ', 'Omega': 'Ω',
    'rightarrow': '→', 'leftarrow': '←', 'leftrightarrow': '↔', 'to': '→',
    'mapsto': '↦', 'Rightarrow': '⇒', 'Leftarrow': '⇐', 'Leftrightarrow': '⇔',
    'uparrow': '↑', 'downarrow': '↓', 'updownarrow': '↕',
    'equiv': '≡', 'sim': '∼', 'simeq': '≃', 'cong': '≅', 'propto': '∝',
    'll': '≪', 'gg': '≫', 'le': '≤', 'ge': '≥', 'ne': '≠',
    'circ': '∘', 'bullet': '∙', 'ast': '∗', 'star': '⋆', 'otimes': '⊗',
    'oplus': '⊕', 'ominus': '⊖', 'odot': '⊙', 'oslash': '⊘',
    'in': '∈', 'notin': '∉', 'ni': '∋', 'subset': '⊂', 'supset': '⊃',
    'subseteq': '⊆', 'supseteq': '⊇', 'cup': '∪', 'cap': '∩', 'emptyset': '∅',
    'forall': '∀', 'exists': '∃', 'neg': '¬', 'land': '∧', 'lor': '∨',
    'setminus': '∖', 'wedge': '∧', 'vee': '∨', 'oint': '∮', 'ell': 'ℓ',
    'hbar': 'ℏ', 'perp': '⊥', 'parallel': '∥', 'angle': '∠', 'triangle': '△',
    'ldots': '…', 'cdots': '⋯', 'vdots': '⋮', 'ddots': '⋱', 'prime': '′',
    'sin': 'sin', 'cos': 'cos', 'tan': 'tan', 'arcsin': 'arcsin',
    'arccos': 'arccos', 'arctan': 'arctan', 'lim': 'lim', 'log': 'log',
    'ln': 'ln', 'exp': 'exp', 'min': 'min', 'max': 'max', 'det': 'det',
}
ARGUMENTS = localized(lambda: {
    'frac': ('a/b', tr('Numerator'), tr('Denominator')), 'sqrt': ('√x', tr('Radicand')),
    'hat': ('x̂', tr('Expression')), 'bar': ('x̄', tr('Expression')), 'vec': ('x⃗', tr('Expression')),
    'dot': ('ẋ', tr('Expression')), 'ddot': ('ẍ', tr('Expression')), 'tilde': ('x̃', tr('Expression')),
    'overline': ('x̅', tr('Expression')), 'mathrm': ('Ab', tr('Expression in upright type')),
})
TITLES = localized(lambda: {
    'times': tr('Multiply'), 'cdot': tr('Centered dot'), 'pm': tr('Plus or minus'), 'div': tr('Divide'),
    'approx': tr('Approximately equal'), 'leq': tr('Less than or equal'), 'geq': tr('Greater than or equal'), 'neq': tr('Not equal'),
    'infty': tr('Infinity'), 'sum': tr('Summation'), 'int': tr('Integral'), 'prod': tr('Product'), 'partial': tr('Partial derivative'),
    'frac': tr('Fraction'), 'sqrt': tr('Square root'), 'dot': tr('First derivative'), 'ddot': tr('Second derivative'),
    'vec': tr('Vector'), 'hat': tr('Hat'), 'bar': tr('Overbar'), 'overline': tr('Overbar'),
    'tilde': tr('Tilde'), 'mathrm': tr('Upright roman'),
})
ORDER = tuple(dict.fromkeys(('times', 'cdot', 'pm', 'div', 'frac', 'sqrt', 'approx',
                             'leq', 'geq', 'neq', 'alpha', 'beta', 'pi', *SYMBOLS, *ARGUMENTS)))
COMMAND = re.compile(r'(?<![\\₩￦])[\\₩￦]([A-Za-z]*)\Z')
CITE = re.compile(r'(?<!\\)\\(?:cite[A-Za-z]*|(?:paren|text|auto|foot|full|footfull|super|smart|no|author|year|[Cc])cite[A-Za-z]*|Cite[A-Za-z]*)\*?(?:\s*\[[^\]]*\]){0,2}\s*\{([^{}]+)\}')


def citation_keys(tex):
    match = CITE.fullmatch(tex or '')
    if not match or tex.startswith(r'\nocite'):
        return []
    return [key.strip() for key in match[1].split(',') if key.strip() and key.strip() != '*']


def completions(prefix):
    exact = [k for k in ORDER if k.startswith(prefix)]
    others = [k for k in ORDER if k not in exact and k.lower().startswith(prefix.lower())]
    return sorted(exact, key=lambda k: k != prefix) + others


def inline(name, args=()):
    if name not in ORDER or len(args) != len(ARGUMENTS.get(name, ())[1:]):
        raise ValueError(tr('Check the math command and arguments.'))
    result = '$\\' + name
    for arg in args:
        arg = arg.strip()
        if not arg or any(c in arg for c in ('\n', '\r', '$', '%')):
            raise ValueError(tr('Enter a single line of math in each field without $.'))
        level = 0
        for token in re.findall(r'\\.|[{}]|\\$', arg):
            if token == '{':
                level += 1
            if token == '}':
                level -= 1
            if level < 0 or token == '\\':
                raise ValueError(tr('Check brackets and backslashes.'))
        if level:
            raise ValueError(tr('Match opening and closing braces.'))
        result += '{' + arg + '}'
    return result + '$'
