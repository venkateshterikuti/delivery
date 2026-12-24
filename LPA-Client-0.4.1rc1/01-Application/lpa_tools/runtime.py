"""Local specification runtime shared by CLI, application adapters and mock tests."""
from pathlib import Path
from .common import LPAError, read_json, digest
from .mapping import render_request, check_profile
from .responses import analyze_response
from .requirements import compile_requirements
from .xml_tools import compile_schema, compile_response_schema, validate_request


from .input_pack import resolve_adjacent_input_pack
from .packaged_resources import resource_path


class Toolkit:
    def __init__(self, config_path=None):
        self.path = Path(config_path).resolve() if config_path else None
        if self.path:
            self.config = resolve_adjacent_input_pack(self.path, read_json(self.path))

            def local(key):
                return self.path.parent / self.config[key]

            catalog_path, rules_path = local('catalog'), local('rules')
            errors_path = local('error_reference')
            feedback_path = local('feedback_reference') if self.config.get('feedback_reference') else None
            response_field_path = local('response_field_reference') if self.config.get('response_field_reference') else None
            schema_root, request_entry = local('schema_root'), self.config['request_entry']
            response_root, response_manifest = local('response_schema_root'), local('response_schema_manifest')
            response_id = self.config['response_schema_id']
        else:
            catalog_path = resource_path('catalog.json')
            rules_path = resource_path('rules.json')
            errors_path = resource_path('errors.json')
            feedback_path = response_field_path = None
            schema_root = resource_path('request-schema')
            request_entry = 'lpa/request/LPALoanAssessmentServiceRequest_v1.0.0.xsd'
            response_root, response_manifest = resource_path('response-schema'), resource_path('response-schema/manifest.json')
            response_id = digest(read_json(response_manifest))
            self.config = {'response_schema_id': response_id}
        self.catalog = read_json(catalog_path)
        self.rules = read_json(rules_path)
        self.errors = read_json(errors_path)
        self.feedback = read_json(feedback_path) if feedback_path else None
        self.response_fields = read_json(response_field_path) if response_field_path else None
        self.request_schema = compile_schema(schema_root, request_entry, self.catalog)
        self.response_schema = compile_response_schema(response_root, response_manifest, response_id)
        self.requirements = compile_requirements(self.catalog)
        self.identity = digest({'catalog': self.catalog['catalog_id'], 'rules': digest(self.rules),
                                'request_requirements': digest(self.requirements), 'response': response_id,
                                'response_fields': digest(self.response_fields) if self.response_fields else None})

    def build(self, data, profile, context=None):
        check_profile(profile, self.catalog)
        xml = render_request(data, profile, self.catalog)
        report = self.validate(xml, context if context is not None else profile.get("validation_context"))
        if report['status'] != 'local_checks_passed':
            return None, report
        return xml, report

    def validate(self, xml, context=None):
        return validate_request(xml, self.request_schema, self.catalog, self.rules, context, self.requirements)

    def analyze(self, xml, http_status=200, include_values=False):
        result = analyze_response(xml, self.errors, http_status, include_values, self.response_schema,
                                  self.feedback, self.response_fields)
        result['response_schema_id'] = self.config['response_schema_id']
        return result
