# Welcome to the demo library

This small library exists so that Relay has something harmless to change. You're welcome to try it.

## Initials

`initials(name)` splits a name wherever there is whitespace, takes the first letter of each word, makes it uppercase and joins the letters together.

```python
>>> from teamplan.names import initials
>>> initials("ada lovelace")
'AL'
```
