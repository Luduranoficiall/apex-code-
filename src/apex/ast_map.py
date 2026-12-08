from pathlib import Path
from tree_sitter import Parser
from tree_sitter_language_pack import get_language

EXT_TO_LANG = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".cs": "c_sharp",
}

IGNORE_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", ".apex"}

SYMBOL_NODES = {
    "function_definition", "async_function_definition", "class_definition",
    "function_declaration", "method_definition", "class_declaration",
    "interface_declaration", "type_alias_declaration", "arrow_function",
    "function_item", "struct_item", "enum_item", "impl_item", "trait_item",
    "method_declaration", "type_declaration",
}


def extract_file_symbols(file_path: Path, lang_name: str) -> list[str]:
    try:
        code_bytes = file_path.read_bytes()
        parser = Parser(get_language(lang_name))
        tree = parser.parse(code_bytes)
    except Exception:
        return []

    lines = code_bytes.decode("utf-8", errors="ignore").splitlines()
    symbols: list[str] = []

    def walk(node, depth: int = 0):
        if node.type in SYMBOL_NODES:
            start_line = node.start_point[0]
            if 0 <= start_line < len(lines):
                sig = lines[start_line].strip()
                if len(sig) > 120:
                    sig = sig[:117] + "..."
                indent = "  " * min(depth, 3)
                symbols.append(f"{indent}L{start_line + 1}: {sig}")
            depth += 1

        for child in node.children:
            walk(child, depth)

    walk(tree.root_node)
    return symbols


def build_repo_map(root: Path, max_files: int = 200) -> str:
    sections: list[str] = []
    count = 0

    for path in sorted(root.rglob("*")):
        if count >= max_files:
            break
        rel = path.relative_to(root)
        if any(part in IGNORE_DIRS for part in rel.parts) or not path.is_file():
            continue

        lang = EXT_TO_LANG.get(path.suffix.lower())
        if not lang:
            continue

        syms = extract_file_symbols(path, lang)
        if syms:
            sections.append(f"## {rel}\n" + "\n".join(syms))
            count += 1

    return "\n\n".join(sections) if sections else "(Nenhum arquivo de código mapeado)"
