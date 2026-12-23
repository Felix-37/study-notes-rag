# Databases: transactions and indexes

A transaction is a group of operations that succeeds or fails as a whole. ACID stands for atomicity, consistency, isolation and durability. Durability is usually obtained with a write-ahead log: the change is written to the log before the data pages, and after a crash the log is replayed.

Isolation levels, from weakest to strongest: read uncommitted, read committed, repeatable read and serializable. A dirty read sees data that another transaction has not committed. A non-repeatable read gets two different values for the same row. A phantom read finds new rows when it repeats the same search. In the course project we use read committed, except for the seat booking transaction, which runs as serializable.

Two transactions that each hold a lock the other one needs are in deadlock. The database detects the cycle and aborts one of them, so the application must be ready to try again. Taking locks always in the same order prevents it.

Indexes. A B+ tree keeps the keys sorted and all the data pointers in the leaves, which are linked to each other. That makes range searches fast. A hash index only helps with equality. Every index makes writes slower, because it also has to be updated.

A composite index on (last_name, first_name) helps to search by last name, or by last name and first name, but not by first name alone, because of the order of the columns.

In the exercise with the orders table, of 2 million rows, the query went from 1.9 seconds to 12 milliseconds after creating an index on customer_id. An index on the status column was ignored by the planner, since it only has four different values and a full scan was cheaper.
