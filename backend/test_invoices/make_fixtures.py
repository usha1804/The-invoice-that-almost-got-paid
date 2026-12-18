from pathlib import Path

import fitz


OUTPUT = Path(__file__).parent


def create_pdf(name: str, text: str):
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    document.save(OUTPUT / name)
    document.close()


def main():
    create_pdf(
        "01_clean_correct.pdf",
        "Vendor: Acme Supplies\nInvoice Number: INV-1001\nInvoice Date: 2026-01-10\nDue Date: 2026-02-10\nDesk chair 2 x 50.00 = 100.00\nSubtotal: 100.00\nTax: 20.00\nTotal: 120.00\n",
    )
    create_pdf(
        "02_missing_information.pdf",
        "Vendor: Northstar Services\nInvoice Number: INV-2002\nInvoice Date: 2026-02-15\nConsulting 5 x 40.00 = 200.00\nSubtotal: 200.00\n",
    )
    create_pdf(
        "03_incorrect_totals.pdf",
        "Vendor: Metro Print\nInvoice Number: INV-3003\nInvoice Date: 2026-03-01\nDue Date: 2026-02-20\nPrinting 3 x 30.00 = 90.00\nSubtotal: 90.00\nTax: 18.00\nTotal: 99.00\n",
    )
    create_pdf(
        "04_duplicate.pdf",
        "Vendor: Acme Supplies\nInvoice Number: INV-1001\nInvoice Date: 2026-01-10\nDue Date: 2026-02-10\nDesk chair 2 x 50.00 = 100.00\nSubtotal: 100.00\nTax: 20.00\nTotal: 120.00\n",
    )
    create_pdf(
        "05_messy.pdf",
        "NORTHSTAR // billing document\nInvoice# NS-7789\nDated 12/03/2026\nPay by 03/25/2026\nRepair visit ... 1 125.00 125.00\nVAT   £25\nAmount due  £150\n",
    )


if __name__ == "__main__":
    main()
