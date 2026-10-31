Feature: Catalogue workbench for checked compositions and libraries
  Route a ZAL statement to a registered finite goal, check bounded compositions
  of known algorithms against an independent reference, replay the result, and
  index every checked library with its evidence and the command that rechecks it.

  @atdd-catalogue-workbench
  Scenario: Route, check, replay and index the catalogue workbench and its libraries
    Given the in-tree ZAL frontend, four registered finite goals, the pinned recipe examples and the checked libraries
    When the workbench, adapter, index, CLI, MCP tool, family, idiom and palette suites run under normal and optimized Python
    And the MCP server's registration of the six catalogue tools is checked against a recording stand-in for the MCP SDK, while a session through a real MCP client runs only where the pinned SDK is installed
    And every recorded recipe, family and idiom check is rerun and compared with the committed check record
    And the browser-state tests run under Node
    Then every finite result replays, tampered receipts and stale sources refuse, and negative controls fail with witnesses
    And every index evidence item states its basis, and only evidence rechecked now or bound to the current bytes counts
    And runtime speed, optimality beyond each stated scope, and admission remain outside this scenario
