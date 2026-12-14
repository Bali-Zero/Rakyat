// The server sends a list without a total and takes no offset, so a full answer is the only
// sign that older rows were left out: the screen then says so.

/** The most bank transfers one list request can return. */
export const TRANSFER_LIST_LIMIT = 1000;

/** The rows the Cash book table asks for. */
export const CASH_BOOK_LIMIT = 200;
