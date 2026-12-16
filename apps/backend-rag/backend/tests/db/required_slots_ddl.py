"""Tables a scratch schema of the subject write needs: a change of subject reads the slots, and
migration 473 keys the company papers."""

SLOTS_DDL = """
CREATE TABLE practice_required_documents (
    id serial PRIMARY KEY,
    practice_id integer NOT NULL,
    document_type varchar(50) NOT NULL,
    status varchar(20) DEFAULT 'pending',
    uploaded_file_id integer,
    updated_at timestamptz DEFAULT now()
);
"""

PAPERS_DDL = """
CREATE TABLE company_documents (id serial PRIMARY KEY);
"""
