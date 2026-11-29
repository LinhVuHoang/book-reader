from src.database.repository import delete_book_physically

book_id = 4

delete_book_physically(book_id)

print(f"Deleted book {book_id}")