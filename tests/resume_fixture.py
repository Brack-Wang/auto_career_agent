"""A small, valid, text-bearing PDF generated entirely from fictional facts."""

LINES = [
    "EXAMPLE CANDIDATE - FICTIONAL ACCEPTANCE FIXTURE",
    "candidate@example.invalid",
    "Education: Example University, MS Computer Science, expected 2030",
    "Experience: Example Lab research assistant, 2028-2029",
    "Project: Evaluated text retrieval models using Python and PyTorch",
    "Skills: Python, PyTorch, information retrieval",
    "Interests: machine learning and natural language processing",
    "Target location, work eligibility and availability are not provided.",
]


def resume_pdf():
    # A standard Type1 font keeps this extraction fixture dependency-free.
    commands = ["BT /F1 11 Tf 40 750 Td 20 TL"]
    for line in LINES:
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        commands.append(f"({escaped}) Tj T*")
    commands.append("ET")
    stream = "\n".join(commands).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    data = b"%PDF-1.4\n"
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(data)
    data += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    data += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    data += f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return data
