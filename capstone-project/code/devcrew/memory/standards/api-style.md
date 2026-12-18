# API style guide

## Pagination
List functions take page (starting at 1) and limit parameters. The maximum limit is 100;
raise ValueError for anything larger. A page past the end returns an empty list.

## Error messages
Error messages must not reveal whether an account exists. Use the same message for known
and unknown users.

## Naming
Use snake_case for functions and fields. No abbreviations such as usr or pwd.
