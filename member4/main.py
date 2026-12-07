
from langchain_core.documents import Document

from .retrieval import add_policy_chunks, retrieve_chunks


def main():
    # Temporary sample policy chunks
    policy_chunks = [

        # Travel Policy - Version 1
        Document(
            page_content="Employees must submit travel reimbursement claims within 30 days of completing their trip.",
            metadata={
                "document_name": "Travel Policy",
                "version": "1",
                "section": "Section 4",
                "page": 3,
                "status": "superseded",
                "access_level": "public"
            }
        ),

        # Travel Policy - Version 2
        Document(
            page_content="Employees must submit travel reimbursement claims within 15 days of completing their trip.",
            metadata={
                "document_name": "Travel Policy",
                "version": "2",
                "section": "Section 4",
                "page": 3,
                "status": "approved",
                "access_level": "public"
            }
        ),

        # Travel Policy - Version 2, Section 5
        Document(
            page_content="Employees must obtain manager approval before booking international business travel.",
            metadata={
                "document_name": "Travel Policy",
                "version": "2",
                "section": "Section 5",
                "page": 4,
                "status": "approved",
                "access_level": "public"
            }
        ),

        # Travel Policy - Version 2, Section 6
        Document(
            page_content="Employees can claim accommodation expenses according to the approved travel allowance limits.",
            metadata={
                "document_name": "Travel Policy",
                "version": "2",
                "section": "Section 6",
                "page": 5,
                "status": "approved",
                "access_level": "public"
            }
        ),

        # Travel Policy - Version 3 (Draft)
        Document(
            page_content="Employees must submit travel reimbursement claims within 10 days of completing their trip.",
            metadata={
                "document_name": "Travel Policy",
                "version": "3",
                "section": "Section 4",
                "page": 3,
                "status": "draft",
                "access_level": "public"
            }
        ),

        # HR Policy - Version 1
        Document(
            page_content="HR staff must review employee grievance records within five working days.",
            metadata={
                "document_name": "HR Policy",
                "version": "1",
                "section": "Section 3",
                "page": 2,
                "status": "approved",
                "access_level": "hr"
            }
        ),

        # Expense Policy - Version 1 (Approved)
        Document(
            page_content="Employees can submit expense claims within 20 days.",
            metadata={
                "document_name": "Expense Policy",
                "version": "1",
                "section": "Section 2",
                "page": 2,
                "status": "approved",
                "access_level": "public"
            }
        ),

        # Expense Policy - Version 2 (Also Approved: Conflict)
        Document(
            page_content="Employees can submit expense claims within 10 days.",
            metadata={
                "document_name": "Expense Policy",
                "version": "2",
                "section": "Section 2",
                "page": 2,
                "status": "approved",
                "access_level": "public"
            }
        ),

        # Remote Work Policy - No Approved Version
        Document(
            page_content="Employees can work remotely two days per week.",
            metadata={
                "document_name": "Remote Work Policy",
                "version": "1",
                "section": "Section 1",
                "page": 1,
                "status": "draft",
                "access_level": "public"
            }
        ),

        # Data Policy - Unknown Status
        Document(
            page_content="Employee data must be handled according to company policy.",
            metadata={
                "document_name": "Data Policy",
                "version": "1",
                "section": "Section 1",
                "page": 1,
                "status": "pending_review",
                "access_level": "public"
            }
        )
    ]


    # Store policy chunks in ChromaDB
    add_policy_chunks(policy_chunks)


    # ==========================================
    # TEST 1: EMPLOYEE ACCESS CONTROL
    # ==========================================

    print("\n" + "=" * 50)
    print("TESTING AS EMPLOYEE")
    print("=" * 50)

    question = "How many days does HR have to review employee grievance records?"

    employee_results = retrieve_chunks(
        question,
        user_role="employee",
        top_k=3
    )

    print("Number of passages found:", len(employee_results))

    for result in employee_results:
        print("Text:", result["text"])
        print("Metadata:", result["metadata"])


    # ==========================================
    # TEST 2: HR ACCESS CONTROL
    # ==========================================

    print("\n" + "=" * 50)
    print("TESTING AS HR")
    print("=" * 50)

    hr_results = retrieve_chunks(
        question,
        user_role="hr",
        top_k=3
    )

    print("Number of passages found:", len(hr_results))

    for result in hr_results:
        print("Text:", result["text"])
        print("Metadata:", result["metadata"])


    # ==========================================
    # TEST 3: VERSION-AWARE RETRIEVAL
    # ==========================================

    print("\n" + "=" * 50)
    print("TESTING VERSION-AWARE RETRIEVAL")
    print("=" * 50)

    question = "How many days do employees have to submit travel claims?"

    version_results = retrieve_chunks(
        question,
        user_role="employee",
        top_k=3
    )

    print("Number of passages found:", len(version_results))

    for i, result in enumerate(version_results, start=1):

        print(f"\nResult {i}")
        print("Text:", result["text"])
        print("Document:", result["metadata"]["document_name"])
        print("Version:", result["metadata"]["version"])
        print("Status:", result["metadata"]["status"])
        print("Distance:", result["distance"])


    # ==========================================
    # TEST 4: MULTIPLE APPROVED VERSIONS
    # ==========================================

    print("\n" + "=" * 50)
    print("TESTING VERSION CONFLICT")
    print("=" * 50)

    question = "How many days are allowed for submitting expense claims?"

    expense_results = retrieve_chunks(
        question,
        user_role="employee",
        top_k=5
    )

    # Keep only Expense Policy results
    expense_results = [
        result for result in expense_results
        if result["metadata"]["document_name"] == "Expense Policy"
    ]

    print("Expense Policy passages found:", len(expense_results))

    if len(expense_results) == 0:
        print("Correct: Expense Policy skipped because multiple approved versions exist.")
    else:
        print("Warning: Conflicting policy versions were retrieved.")


    # ==========================================
    # TEST 5: NO APPROVED VERSION
    # ==========================================

    print("\n" + "=" * 50)
    print("TESTING POLICY WITH NO APPROVED VERSION")
    print("=" * 50)

    question = "How many days can employees work remotely?"

    remote_results = retrieve_chunks(
        question,
        user_role="employee",
        top_k=5
    )

    remote_results = [
        result for result in remote_results
        if result["metadata"]["document_name"] == "Remote Work Policy"
    ]

    print("Remote Work Policy passages found:", len(remote_results))

    if len(remote_results) == 0:
        print("Correct: Remote Work Policy skipped because no approved version exists.")
    else:
        print("Warning: A policy without an approved version was retrieved.")


    # ==========================================
    # TEST 6: UNKNOWN DOCUMENT STATUS
    # ==========================================

    print("\n" + "=" * 50)
    print("TESTING POLICY WITH UNKNOWN STATUS")
    print("=" * 50)

    question = "What are the rules for handling employee data?"

    data_results = retrieve_chunks(
        question,
        user_role="employee",
        top_k=5
    )

    data_results = [
        result for result in data_results
        if result["metadata"]["document_name"] == "Data Policy"
    ]

    print("Data Policy passages found:", len(data_results))

    if len(data_results) == 0:
        print("Correct: Data Policy skipped because its status is unknown.")
    else:
        print("Warning: A policy with unknown status was retrieved.")


if __name__ == "__main__":
    main()
