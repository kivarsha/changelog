#!/usr/bin/env ruby
# frozen_string_literal: true

require "json"
require "open3"
require "yaml"

module FactoryWorkflowInvariants
  CONTROL_PLANE = %r{\A(?:CODEOWNERS\z|\.gitleaks[^/]*\z|\.swiftlint[^/]*\z|(?:[^/]+/)*factory\.(?:json|ya?ml)\z|config/factory/|scripts/|\.github/|tests/(?:workflow_invariants_test\.rb|test_(?:assignment_isolation|auto_merge_workflow|canary_probe|ci_concurrency|command_acks|decisions|factory_assignment|diff_inventory|grant|guardrail_report|planner|privacy|register_merge_app|repo_settings|trusted_[^/]+|watchdog)\.py)\z)}i.freeze
  REQUIRED_JOBS = { ".github/workflows/ci.yml" => %w[ci-core], ".github/workflows/ci-ios.yml" => %w[ci-ios] }.freeze
  LEVELS = { "none" => 0, "read" => 1, "write" => 2 }.freeze

  def self.control_plane?(paths)
    paths.any? { |path| CONTROL_PLANE.match?(path) }
  end

  def self.parse(text)
    stream = Psych.parse_stream(text)
    raise ArgumentError, "expected one workflow document" unless stream.children.size == 1
    stream.each do |node|
      next unless node.is_a?(Psych::Nodes::Mapping)

      names = node.children.each_slice(2).map do |key, _|
        raise ArgumentError, "invalid mapping key" unless key.is_a?(Psych::Nodes::Scalar)

        key.value.downcase
      end
      raise ArgumentError, "ambiguous mapping keys" if names.uniq != names || names.include?("<<")
    end
    value = YAML.safe_load(text, aliases: false)
    raise ArgumentError, "workflow must be a mapping" unless value.is_a?(Hash)

    value
  end

  def self.permissions(value)
    raise ArgumentError, "permissions must be an explicit mapping" unless value.is_a?(Hash)

    value.each_with_object({}) do |(key, level), result|
      raise ArgumentError, "invalid permission" unless key.is_a?(String) && LEVELS.key?(level)

      result[key] = LEVELS.fetch(level)
    end
  end

  def self.secret_reference?(value)
    case value
    when String
      value.scan(/\$\{\{(.*?)\}\}/m).any? { |expression| expression.first.match?(/\bsecrets\b/i) }
    when Hash
      value.any? { |key, entry| secret_reference?(key) || secret_reference?(entry) }
    when Array
      value.any? { |entry| secret_reference?(entry) }
    else
      false
    end
  end

  def self.target_event?(workflow)
    events = workflow.fetch("on", workflow[true])
    case events
    when String then events == "pull_request_target"
    when Array then events.include?("pull_request_target")
    when Hash then events.key?("pull_request_target")
    else false
    end
  end

  def self.untrusted_branch?(workflow)
    events = workflow.fetch("on", workflow[true])
    return %w[pull_request push].include?(events) if events.is_a?(String)
    return !(events & %w[pull_request push]).empty? if events.is_a?(Array)
    raise ArgumentError, "invalid workflow events" unless events.is_a?(Hash)

    push = events["push"]
    main_only = push.is_a?(Hash) && push["branches"] == ["main"] &&
      (push.keys - %w[branches paths paths-ignore]).empty?
    events.key?("pull_request") || (events.key?("push") && !main_only)
  end

  def self.check_keys(mapping, fields)
    raise ArgumentError, "expected mapping" unless mapping.is_a?(Hash)
    raise ArgumentError, "ambiguous workflow keys" if mapping.keys.any? do |key|
      key.is_a?(String) && fields.include?(key.downcase) && key != key.downcase
    end
  end

  def self.workflow_run_event?(workflow)
    events = workflow.fetch("on", workflow[true])
    events == "workflow_run" ||
      (events.is_a?(Array) && events.include?("workflow_run")) ||
      (events.is_a?(Hash) && events.key?("workflow_run"))
  end

  def self.workflow_run_only?(events)
    events == "workflow_run" || events == ["workflow_run"] ||
      (events.is_a?(Hash) && events.keys == ["workflow_run"])
  end

  def self.preserves_preflight?(workflow, original)
    core = workflow.dig("jobs", "ci-core")
    base_core = original.dig("jobs", "ci-core")
    return false unless core.is_a?(Hash) && base_core.is_a?(Hash) && core["steps"].is_a?(Array)

    # Execution settings can suppress the guard even when its script stays intact.
    execution = %w[needs runs-on container services strategy defaults env]
    workflow.slice("defaults", "env") == original.slice("defaults", "env") &&
      workflow.dig("jobs", "ci-preflight") == original.dig("jobs", "ci-preflight") &&
      core.slice(*execution) == base_core.slice(*execution) &&
      core["steps"].first == base_core.fetch("steps").first
  end

  def self.validate(path, text, base_text, trusted_environments)
    workflow = parse(text)
    check_keys(workflow, %w[on jobs permissions defaults env])
    events = workflow.fetch("on", workflow[true])
    check_keys(events, %w[pull_request pull_request_target workflow_run push]) if events.is_a?(Hash)
    raise ArgumentError, "ambiguous workflow events" if workflow.key?("on") && workflow.key?(true)
    errors = []
    errors << "#{path}: pull_request_target is forbidden" if target_event?(workflow)
    root_permissions = permissions(workflow["permissions"])
    errors << "#{path}: top-level permissions must be empty" unless root_permissions.empty?

    jobs = workflow["jobs"]
    raise ArgumentError, "jobs must be a nonempty mapping" unless jobs.is_a?(Hash) && !jobs.empty?

    if REQUIRED_JOBS.key?(path) && base_text
      original = parse(base_text)
      if path == ".github/workflows/ci.yml" && original.fetch("jobs").key?("ci-preflight") && !preserves_preflight?(workflow, original)
        errors << "#{path}: preserve protected preflight and its prerequisite success guard"
      end
      base_events = original.fetch("on", original[true])
      if base_events.is_a?(Hash) && base_events.key?("pull_request")
        errors << "#{path}: preserve required pull request trigger" unless
          events.is_a?(Hash) && events.key?("pull_request") && events["pull_request"] == base_events["pull_request"]
      end
    end

    REQUIRED_JOBS.fetch(path, []).each do |name|
      errors << "#{path}: required job missing" unless jobs.key?(name)
    end
    errors << "#{path}: top-level secret reference" if secret_reference?(workflow.reject { |key, _| key == "jobs" })
    jobs.each do |name, job|
      raise ArgumentError, "job must be a mapping" unless job.is_a?(Hash)
      check_keys(job, %w[name if needs continue-on-error steps permissions secrets environment uses runs-on container services strategy defaults env])
      if REQUIRED_JOBS.fetch(path, []).include?(name)
        errors << "#{path}: required job renamed or skippable" unless job.fetch("name", name) == name &&
          ((!job.key?("needs") && !job.key?("if")) || ["always()", "${{ always() }}"].include?(job["if"])) &&
          job.fetch("continue-on-error", false) == false
      end

      effective = job.key?("permissions") ? permissions(job["permissions"]) : root_permissions
      errors << "#{path}: CI jobs must not have write permissions" if REQUIRED_JOBS.key?(path) && effective.value?(2)
      if untrusted_branch?(workflow) && (effective.value?(2) || secret_reference?(job))
        errors << "#{path}: untrusted branches must not receive secrets or write permissions"
      end
      errors << "#{path}: inherited reusable-workflow secrets are forbidden" if job["secrets"] == "inherit"
      environment = job["environment"]
      environment = environment["name"] if environment.is_a?(Hash)
      if secret_reference?(job) && !trusted_environments.include?(environment)
        errors << "#{path}: secret reference outside a verified main-only environment"
      end
      steps = job["steps"] || []
      raise ArgumentError, "steps must be a sequence" unless steps.is_a?(Array)
      steps.each { |step| check_keys(step, %w[uses run with]) }

      uses = [job["uses"]] + steps.filter_map { |step| step.is_a?(Hash) ? step["uses"] : nil }
      uses.compact.each do |action|
        unless action.is_a?(String) && !action.start_with?(".", "docker://") &&
            action.match?(/\A[^@\s]+@[0-9a-f]{40}(?:[0-9a-f]{24})?\z/)
          errors << "#{path}: action is not pinned to a full commit SHA"
        end
        if target_event?(workflow) && action.is_a?(String) && action.start_with?("actions/checkout@")
          errors << "#{path}: checkout is forbidden on pull_request_target"
        end
      end
      if workflow_run_event?(workflow)
        steps.each do |step|
          action = step["uses"].to_s.downcase
          errors << "#{path}: workflow_run must not consume run artifacts" if action.start_with?("actions/download-artifact@")
          next unless action.start_with?("actions/checkout@")

          options = step["with"].is_a?(Hash) ? step["with"] : {}
          check_keys(options, %w[ref repository])
          trusted_ref = ["main", "${{ github.workflow_sha }}"].include?(options["ref"]) ||
            (workflow_run_only?(events) && options["ref"] == "${{ github.sha }}")
          errors << "#{path}: workflow_run checkout must use protected policy" unless
            trusted_ref && !options.key?("repository")
        end
      end
      if target_event?(workflow) || workflow_run_event?(workflow)
        steps.each do |step|
          next unless step.is_a?(Hash) && step.key?("run")

          errors << "#{path}: explicit PR-head fetch is forbidden" if step["run"].to_s.match?(/refs\/pull\/|github\.event\.(?:pull_request\.head|workflow_run\.head_sha)/i)
        end
      end
    end
    errors
  end

  def self.git(*args)
    stdout, _stderr, status = Open3.capture3("git", *args)
    raise ArgumentError, "git inspection failed" unless status.success?

    stdout
  end

  # stdin carries API blobs as data. Never load a file named by the PR.
  def self.overlay
    data = JSON.parse($stdin.read)
    base = git("rev-parse", "HEAD").strip
    return 1 unless data.fetch("base") == base

    tree = git("ls-tree", "-r", "-z", base, "--", ".github/workflows/").split("\0")
    workflows = {}
    tree.each do |entry|
      stat, path = entry.split("\t", 2)
      next unless path.end_with?(".yml", ".yaml")

      mode, type, oid = stat.split
      return 1 unless %w[100644 100755].include?(mode) && type == "blob"

      workflows[path] = git("cat-file", "blob", oid)
    end
    original = workflows.dup
    data.fetch("workflows").each do |change|
      path = change.fetch("path")
      return 1 unless change.fetch("old") == original[path] && change.fetch("new").is_a?(String)

      workflows[path] = change["new"]
    end
    return 1 unless (REQUIRED_JOBS.keys - workflows.keys).empty?

    workflows.all? { |path, text| validate(path, text, original[path], data.fetch("environments")).empty? } ? 0 : 1
  end

  def self.main(args)
    return overlay if args == ["--overlay"]

    base, head, *trusted_environments = args
    raise ArgumentError, "expected base and head commit SHAs" unless [base, head].all? { |sha| sha&.match?(/\A[0-9a-f]{40}(?:[0-9a-f]{24})?\z/) }

    paths = git("diff", "--name-only", "--no-renames", "-z", base, head, "--").split("\0")
    base_workflows = git("ls-tree", "-r", "--name-only", "-z", base, "--", ".github/workflows").split("\0").grep(/\.ya?ml\z/)
    workflows = git("ls-tree", "-r", "--name-only", "-z", head, "--", ".github/workflows").split("\0").grep(/\.ya?ml\z/)
    errors = []
    (base_workflows - workflows).each { |path| errors << "#{path}: existing workflow removed" }
    REQUIRED_JOBS.each_key { |path| errors << "#{path}: required workflow missing" unless workflows.include?(path) }
    workflows.each do |path|
      old = base_workflows.include?(path) ? git("show", "#{base}:#{path}") : nil
      errors.concat(validate(path, git("show", "#{head}:#{path}"), old, trusted_environments))
    end
    puts JSON.generate({ "control_plane" => control_plane?(paths), "errors" => errors })
    errors.empty? ? 0 : 1
  rescue ArgumentError, Psych::Exception
    warn "Unable to evaluate workflow invariants; refusing the change."
    1
  end
end

exit FactoryWorkflowInvariants.main(ARGV) if $PROGRAM_NAME == __FILE__
