#! python3  # noqa: E265

"""Export of the catalog to text formats.

The rows are ready to be written: texts already translated and secrets already hidden.
"""

# standard
import csv
import io
from collections.abc import Iterable, Sequence

# ############################################################################
# ########## Functions #############
# ##################################


def to_csv(
    header: Sequence[str], rows: Iterable[Sequence[str]], delimiter: str = ","
) -> str:
    """Export to CSV.

    :param header: titles of the columns
    :type header: Sequence[str]
    :param rows: values, one row per service
    :type rows: Iterable[Sequence[str]]
    :param delimiter: spreadsheets expect ";" where the decimal separator is ","
    :type delimiter: str

    :return: content of the file
    :rtype: str
    """
    output = io.StringIO()
    writer = csv.writer(output, delimiter=delimiter, lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        # A spreadsheet runs a cell that starts with one of these characters as a formula.
        # The names may come from the profile of another user: they are neutralized.
        writer.writerow(
            [
                f"'{cell}" if cell.startswith(("=", "+", "-", "@")) else cell
                for cell in row
            ]
        )
    return output.getvalue()


def to_markdown(
    title: str, header: Sequence[str], rows: Iterable[Sequence[str]]
) -> str:
    """Export to a Markdown table.

    :param title: title of the document
    :type title: str
    :param header: titles of the columns
    :type header: Sequence[str]
    :param rows: values, one row per service
    :type rows: Iterable[Sequence[str]]

    :return: content of the file
    :rtype: str
    """

    def line(cells: Iterable[str]) -> str:
        # "|" and line breaks would break the table
        escaped = (
            " ".join(cell.replace("\\", "\\\\").replace("|", "\\|").split())
            for cell in cells
        )
        return f"| {' | '.join(escaped)} |"

    lines = [f"# {title}", "", line(header), line("---" for _ in header)]
    lines.extend(line(row) for row in rows)
    return "\n".join(lines) + "\n"
