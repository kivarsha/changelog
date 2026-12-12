#!/usr/bin/env ruby
# frozen_string_literal: true

require "json"
require "open3"
require "yaml"

module FactoryWorkflowInvariants
  CONTROL_PLANE = %r{\A(?:CODEOWNERS\z|\.gitleaks[^/]*\z|\.swiftlint[^/]*\z|(?:[^/]+/)*factory\.(?:json|ya?ml)\z|config/factory/|scripts/(?:factory/|repo-settings/|install-ci-tools\.sh\z|check\.sh\z)|\.github/|tests/(?:workflow_invariants_test\.rb|test_(?:agent_checks|assignment_isolation|auto_merge_workflow|canary_probe|ci_concurrency|command_acks|decisions|factory_assignment|diff_inventory|grant|planner|privacy|repo_settings|watchdog)\.py)\z)}i.freeze
  REQUIRED_JOBS = { ".github/workflows/ci.yml" => %w[ci-core], ".github/workflows/ci-ios.yml" => %w[ci-ios] }.freeze
  WRITE_JOBS = {
    ".github/workflows/factory-auto-merge.yml" => "enable",
    ".github/workflows/factory-watchdog.yml" => "update_behind"
  }.freeze
  TOKEN_ACTION = "actions/create-github-app-token@f418cff399f7aef4c2f0ad47e25ca7a6abbdd6fc"
  UNTRUSTED_SOURCE = %r{
    \$\{\{ | refs/pull/ | \b(?:curl|wget)\b |
    \bgh\s+(?:pr\s+checkout|repo\s+clone|run\s+download)\b |
    \bgit\b[^\n;&|]*\s(?:fetch|clone|checkout|switch|pull)\b
  }ix.freeze
  TOKEN_INPUTS = {
    "private-key" => "${{ secrets.FACTORY_APP_PRIVATE_KEY }}",
    "client-id" => "${{ vars.FACTORY_APP_CLIENT_ID }}",
    "owner" => "${{ github.repository_owner }}",
    "repositories" => "changelog",
    "permission-contents" => "write",
    "permission-pull-requests" => "write",
    "permission-workflows" => "write"
  }.freeze
  LEVELS = { "none" => 0, "read" => 1, "write" => 2 }.freeze

  def self.control_plane?(paths)
    paths.any? { |path| CONTROL_PLANE.match?(path) }
  end

  def self.parse(text)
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

  def self.secret_reference?(value, implicit: false, &forbidden)
    case value
    when String
      expressions = implicit ? [value] : value.scan(/\$\{\{((?:'(?:''|[^'])*'|[^'}]|\}(?!\}))*+)\}\}/m).flatten
      expressions.any? do |expression|
        expression.scan(/\bsecrets\b(?:\s*\.\s*([a-z_][a-z0-9_]*))?/i).any? { |(name)| forbidden.nil? || forbidden.call(name) }
      end
    when Hash
      value.any? { |key, entry| secret_reference?(key, &forbidden) || secret_reference?(entry, implicit: key == "if", &forbidden) }
    when Array
      value.any? { |entry| secret_reference?(entry, &forbidden) }
    else
      false
    end
  end

  def self.token_step?(step, job_name)
    inputs = TOKEN_INPUTS
    inputs = inputs.merge("permission-checks" => "read", "permission-statuses" => "read") if job_name == "enable"
    step.is_a?(Hash) && step["uses"] == TOKEN_ACTION && step["id"] == "app-token" &&
      step["with"] == inputs && step["continue-on-error"] == true &&
      (step.keys - %w[name id uses with continue-on-error]).empty? && !secret_reference?(step["name"])
  end

  def self.write_job_errors(path, name, workflow, job, steps)
    errors = []
    events = workflow.fetch("on", workflow[true])
    triggers = events.is_a?(Hash) ? events.keys : Array(events)
    allowed = %w[schedule workflow_dispatch]
    ci_completion = events.is_a?(Hash) && events["workflow_run"] == { "workflows" => ["CI"], "types" => ["completed"] }
    allowed << "workflow_run" if name == "update_behind" && ci_completion
    allowed << "workflow_run" if name == "enable" && events.is_a?(Hash) &&
      events["workflow_run"] == { "workflows" => ["CI", "CI iOS"], "types" => ["completed"] }
    errors << "#{path}: untrusted factory-write trigger" unless !triggers.empty? && (triggers - allowed).empty?
    main_guard = "github.ref == 'refs/heads/main'"
    guards = [main_guard]
    checkout_ref = "${{ github.sha }}"
    if name == "update_behind"
      update_guard = "#{main_guard} && !inputs.probe_pr && github.event.schedule != '17 4 * * *'"
      if ci_completion
        guards = ["#{update_guard} && github.event_name != 'workflow_run'"]
        checkout_ref = "main"
      else
        guards << update_guard
      end
    end
    errors << "#{path}: factory-write requires main" unless guards.any? { |g| [g, "${{ #{g} }}"].include?(job["if"]) }
    token_steps, other_steps = steps.partition { |step| token_step?(step, name) }
    errors << "#{path}: expected exactly one vetted App token step" unless token_steps.size == 1
    errors << "#{path}: unexpected factory-write secret reference" if secret_reference?(job.merge("steps" => other_steps))
    other_steps.each do |step|
      next unless step.is_a?(Hash)

      if step.key?("uses")
        checkout = name == "update_behind" && step["uses"].to_s.match?(/\Aactions\/checkout@[0-9a-f]{40}\z/) &&
          step["with"] == { "ref" => checkout_ref, "persist-credentials" => false }
        errors << "#{path}: untrusted factory-write action or checkout" unless checkout
      elsif UNTRUSTED_SOURCE.match?(step["run"].to_s)
        errors << "#{path}: fetching or executing PR code is forbidden"
      end
    end
    errors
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

  def self.workflow_run_event?(workflow)
    events = workflow.fetch("on", workflow[true])
    events == "workflow_run" ||
      (events.is_a?(Array) && events.include?("workflow_run")) ||
      (events.is_a?(Hash) && events.key?("workflow_run"))
  end

  def self.validate(path, text, base_text, trusted_environments)
    workflow = parse(text)
    errors = []
    root_permissions = permissions(workflow["permissions"])
    errors << "#{path}: top-level permissions must be empty" unless root_permissions.empty?

    jobs = workflow["jobs"]
    raise ArgumentError, "jobs must be a mapping" unless jobs.is_a?(Hash)

    REQUIRED_JOBS.fetch(path, []).each do |name|
      errors << "#{path}: required job missing" unless jobs.key?(name)
    end
    errors << "#{path}: top-level secret reference" if secret_reference?(workflow.reject { |key, _| key == "jobs" })
    jobs.each do |name, job|
      raise ArgumentError, "job must be a mapping" unless job.is_a?(Hash)

      effective = job.key?("permissions") ? permissions(job["permissions"]) : root_permissions
      errors << "#{path}: CI jobs must not have write permissions" if REQUIRED_JOBS.key?(path) && effective.value?(2)
      errors << "#{path}: inherited reusable-workflow secrets are forbidden" if job["secrets"] == "inherit"
      environment = job["environment"]
      environment = environment["name"] if environment.is_a?(Hash)
      errors << "#{path}: dynamic environment name is forbidden" if environment.to_s.include?("${{")
      write_job = WRITE_JOBS[path] == name
      if secret_reference?(job) && !trusted_environments.include?(environment)
        errors << "#{path}: secret reference outside a verified main-only environment"
      end
      steps = job["steps"] || []
      raise ArgumentError, "steps must be a sequence" unless steps.is_a?(Array)

      if write_job
        errors << "#{path}: expected verified factory-write environment" unless
          environment == "factory-write" && trusted_environments.include?(environment)
        errors.concat(write_job_errors(path, name, workflow, job, steps))
      else
        errors << "#{path}: factory-write job is not allowlisted" if environment.to_s.casecmp?("factory-write")
        if secret_reference?(job) { |secret| secret.nil? || secret.casecmp?("FACTORY_APP_PRIVATE_KEY") }
          errors << "#{path}: private key or dynamic secrets access is forbidden"
        end
      end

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
          next unless step.is_a?(Hash) && step["uses"].is_a?(String) && step["uses"].start_with?("actions/checkout@")

          options = step["with"].is_a?(Hash) ? step["with"] : {}
          errors << "#{path}: workflow_run checkout must use main or a full commit SHA" unless
            options["ref"].is_a?(String) && options["ref"].match?(/\A(?:main|[0-9a-f]{40}(?:[0-9a-f]{24})?)\z/)
          errors << "#{path}: workflow_run checkout must use the current repository" if options.key?("repository")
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

  def self.main(args)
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
