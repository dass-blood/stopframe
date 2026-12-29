# Security

## Reporting a problem

Please do not put the details in a public issue. Use **Report a vulnerability** on the [Security tab](https://github.com/dass-blood/stopframe/security). If the button is not there, open an issue that only asks for a private contact, and leave out what you found.

Include the stopframe, GDB and Blood versions, and a small program that shows the problem if you can. Fixes go into the latest release only.

## What to expect from stopframe

`stopframe run` and the MCP tools execute the program you give them, with your permissions. There is no sandbox. Do not point them at a binary you would not run yourself, and think about who can reach the MCP server before you connect it to anything.

Reports contain the program's arguments and local variables, so they can contain secrets. Check them before pasting one into an issue.

These count as vulnerabilities:

- A binary, its debug info or its memory making stopframe or its printers run code outside the debugged program.
- An MCP request doing more than running the named binary with the given arguments.
- Report or temporary files that other users can read or replace.

A wrong decoded value is an ordinary bug. Please report it as one.
