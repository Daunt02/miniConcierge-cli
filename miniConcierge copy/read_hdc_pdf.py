import PyPDF2

def read_pdf(file_path):
    try:
        with open(file_path, 'rb') as f:
            pdf = PyPDF2.PdfReader(f)
            text = "\n".join(page.extract_text() for page in pdf.pages)
            print(text)
    except Exception as e:
        print(f"Error reading {file_path}: {e}")

if __name__ == '__main__':
    read_pdf(r"c:\Users\yumja\miniConciergev_2_35_MVP\mnt\data\miniConcierge HDC – Review, Critical Analysis, and a New Research Branch.pdf")
