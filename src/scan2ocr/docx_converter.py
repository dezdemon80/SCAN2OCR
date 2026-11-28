"""HTML -> DOCX conversion through pandoc."""
import os
import subprocess

from . import config


def html_to_docx(html_content, output_path):
    """Convert an HTML string to DOCX through pandoc.

    Args:
        html_content: HTML code (string).
        output_path: path of the output .docx file.

    Returns:
        str — path of the created file.
    """
    # Write the HTML to a temporary file
    tmp_html = output_path + ".tmp.html"
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(html_content)

    try:
        pandoc_cmd = config.PANDOC
        cmd = [
            pandoc_cmd,
            "-f", "html",
            "-t", "docx",
            "--standalone",
            "-o", output_path,
            tmp_html,
        ]

        # Extend PATH for pandoc if it is not on PATH
        env = os.environ.copy()
        pandoc_dir = os.path.dirname(pandoc_cmd)
        if pandoc_dir and pandoc_dir not in env.get("PATH", ""):
            env["PATH"] = pandoc_dir + os.pathsep + env.get("PATH", "")

        subprocess.run(cmd, check=True, capture_output=True, text=True, env=env)

        # Check the result
        if not os.path.isfile(output_path):
            raise RuntimeError(f"pandoc did not create the file: {output_path}")

        return output_path

    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr or ""
        raise RuntimeError(f"pandoc failed: {stderr}") from exc
    finally:
        # Remove the temporary HTML
        if os.path.isfile(tmp_html):
            os.remove(tmp_html)


def html_file_to_docx(html_path, output_path):
    """Convert an HTML file to DOCX through pandoc.

    Args:
        html_path: path of the HTML file.
        output_path: path of the output .docx file.

    Returns:
        str — path of the created file.
    """
    if not os.path.isfile(html_path):
        raise FileNotFoundError(f"HTML file not found: {html_path}")

    return html_to_docx(open(html_path, "r", encoding="utf-8").read(), output_path)
