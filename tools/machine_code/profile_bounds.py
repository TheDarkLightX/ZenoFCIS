"""Fixed admission data shared by otherwise independent encoder and decoder.

These values define the existing problem profiles. Changing one requires a new
profile, measured qualification and receipt replay; environment cost settings
cannot change them. This module imports no encoder, proposer or solver.
"""

# The registered profiles 1-3 deliberately bounded the admitted body and bytes
# in 2.7. Existing problems and receipts depend on these admission boundaries.
MAX_BODY_INSTRUCTIONS = 16
MAX_CODE_BYTES = 256

# Longest instruction admitted by these grammars: x86 MOVABS, imm64 plus opcode.
MAX_INSTRUCTION_BYTES = 10
# Longest registered terminal return: one uncompressed RV64I instruction.
MAX_RETURN_BYTES = 4

# The budget profiles' file-size qualification fits 1,024 ten-byte instructions
# in the original 64-KiB per-file format (36-KB receipt; 51-KB assembler listing).
BUDGET_MAX_BODY_INSTRUCTIONS = 1024
BUDGET_MAX_CODE_BYTES = MAX_INSTRUCTION_BYTES * BUDGET_MAX_BODY_INSTRUCTIONS + MAX_RETURN_BYTES

# Profile 4's front-end ladder measured <=2.0 s at 8,192 instructions; doubling
# reached its five-second planning budget under load. This is profile identity.
V4_MAX_BODY_INSTRUCTIONS = 8192
V4_MAX_CODE_BYTES = MAX_INSTRUCTION_BYTES * V4_MAX_BODY_INSTRUCTIONS + MAX_RETURN_BYTES

# ISA and canonical decimal facts, independent of resource budgets.
WORD_BITS = 64
WORD_SHIFT_MAX = WORD_BITS - 1
WORD_DECIMAL_DIGITS = len(str((1 << WORD_BITS) - 1))
# Closed instruction JSON has at most opcode plus four operands.
MAX_INSTRUCTION_ITEMS = 5
# Existing profile grammar token boundary, unchanged for receipt replay.
MAX_GRAMMAR_TOKEN_CHARS = 32
# Existing problem identifier lengths, retained as part of the closed profiles.
MAX_SHORT_NAME_CHARS = 16
MAX_V4_NAME_CHARS = 32
