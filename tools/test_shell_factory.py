"""Check the raw source boundary of the shipped shell selector."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import shell_factory as factory
from finite_resources import LEGACY_PARSER, ParserPolicy, parser_caps


class ShellFactorySourceTests(unittest.TestCase):
    def test_selection_refuses_changed_parser_policy_source(self):
        description = factory.ROOT / "examples/shell-factory/sqlite-host/shell.json"
        parser_source = factory.ROOT / "integrations/zal/finite_resources.py"
        digest = factory.digest
        changed_digest = factory.hashlib.sha256(parser_source.read_bytes() + b"\n# local edit\n").hexdigest()

        self.assertEqual(factory.select(description)["authority"], "none")
        with patch.object(factory, "digest", side_effect=lambda path: changed_digest if path == parser_source else digest(path)):
            with self.assertRaisesRegex(ValueError, "qualified effect parser source changed"):
                factory.select(description)

    def test_effects_source_uses_the_same_byte_allowance_as_the_parser(self):
        fixture = factory.ROOT / "examples/shell-factory/sqlite-host"
        shipped = (fixture / "effects.zal").read_bytes()
        model = factory.effects.parse(shipped.decode("ascii"))
        # The tighter allowance admits the source and both canonical renderings.
        required = max(len(shipped), *(len(model.render(english).encode()) for english in (False, True)))
        for allowance in (
            LEGACY_PARSER,
            ParserPolicy(required, LEGACY_PARSER.states, LEGACY_PARSER.events),
        ):
            with self.subTest(source_bytes=allowance.source_bytes), TemporaryDirectory() as directory:
                description = Path(directory) / "shell.json"
                effects = description.with_name("effects.zal")
                description.write_bytes((fixture / description.name).read_bytes())
                exact = shipped + b" " * (allowance.source_bytes - len(shipped))
                with parser_caps(allowance):
                    effects.write_bytes(exact)
                    self.assertEqual(factory.select(description)["registry"], factory.effects.identity(model))
                    effects.write_bytes(exact + b"\xff")
                    with self.assertRaisesRegex(ValueError, "effect source exceeds zal/effects/1 byte budget"):
                        factory.select(description)


if __name__ == "__main__":
    unittest.main()
