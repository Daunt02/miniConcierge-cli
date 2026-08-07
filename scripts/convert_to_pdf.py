import os
from fpdf import FPDF

# Replace unicode symbols with ascii representations to avoid fpdf errors
REPLACEMENTS = {
    'Ω': 'Omega',
    'Σ': 'Sigma',
    'ω': 'omega',
    'Δ': 'Delta',
    '—': '-',
    '’': "'",
    '“': '"',
    '”': '"'
}

def clean_text(text):
    for k, v in REPLACEMENTS.items():
        text = text.replace(k, v)
    # Filter any remaining non-latin-1 characters
    return text.encode('latin-1', 'replace').decode('latin-1')

def convert_to_pdf(input_file, output_file):
    print(f"Converting {input_file} to {output_file} via FPDF...")
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Arial", size=11)
    
    with open(input_file, 'r', encoding='utf-8') as f:
        # Read in chunks to avoid massive memory usage if possible, but 3MB is fine
        content = f.read()
    
    cleaned_content = clean_text(content)
    
    # fpdf's multi_cell handles line wrapping
    pdf.multi_cell(0, 5, cleaned_content)
    
    print("Saving PDF...")
    pdf.output(output_file)
    print("Done!")

if __name__ == "__main__":
    convert_to_pdf("miniConcierge_CLI_Extended_Whitepaper.md", "miniConcierge_CLI_Extended_Whitepaper.pdf")
